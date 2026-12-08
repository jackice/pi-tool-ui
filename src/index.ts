import { existsSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';

import { getLanguageFromPath, highlightCode, type ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { Box, Container, Text } from '@earendil-works/pi-tui';

import { cloneDefaultConfig, mapLegacyConfig, type ToolUiConfig } from './config.js';
import { createRequire } from 'node:module';
import { createResolver, type RendererFactory, type RendererLike } from './integration/resolver.js';
import type { ShellPlan } from './integration/card-host.js';
import { migrateSettingsFile, migrationReport } from './migration.js';
import { BashAnimation } from './integration/bash-animation.js';
import { createImageHost, type TerminalImages } from './integration/image-host.js';

const requireLocal = createRequire(import.meta.url);
const uiDeps = { highlightCode, getLanguageFromPath, Text, Container };
const bashDeps = { highlightCode, Text, Box };

function lazyViewFactory(path: string, exportName: string, config: () => ToolUiConfig, deps: object): RendererFactory {
  return (original: RendererLike, plan: ShellPlan) => {
    const module = requireLocal(path) as Record<string, unknown>;
    const create = module[exportName] as (config: () => ToolUiConfig, deps: object) => RendererFactory;
    return create(config, deps)(original, plan);
  };
}

function lazyDiffFactory(mode: 'edit' | 'hashline', config: () => ToolUiConfig): RendererFactory {
  return (original: RendererLike, plan: ShellPlan) => {
    const module = requireLocal('./renderers/diff.js') as { createDiffFactory: (mode: string, deps: object, config: () => ToolUiConfig) => RendererFactory };
    return module.createDiffFactory(mode, { Text, Box }, config)(original, plan);
  };
}

interface Settings {
  toolUi?: unknown;
  editDiff?: { nativeEdit?: unknown };
  terminal?: { images?: TerminalImages; showImages?: boolean };
}

function agentDir(): string {
  return process.env.PI_CODING_AGENT_DIR ?? join(homedir(), '.pi/agent');
}

export default async function (pi: ExtensionAPI) {
  let config: ToolUiConfig = cloneDefaultConfig();
  let terminalImages: TerminalImages;
  let terminalShowImages: boolean | undefined;
  let capturedTui: { terminal: { write(data: string): void } } | undefined;
  const imageHost = createImageHost(() => config, { Text, terminalImages: () => terminalImages, terminalShowImages: () => terminalShowImages });
  let announced = false;
  const animation = new BashAnimation();
  pi.on('tool_execution_start', (event, ctx) => {
    if (ctx.hasUI && config.enabled && config.tools.bash.runningAnimation &&
        event.toolName === 'bash' && event.parentToolCallId === undefined) animation.start(event.toolCallId);
  });
  pi.on('tool_execution_end', (event) => { animation.end(event.toolCallId); });
  pi.on('agent_settled', () => { animation.clear(); });
  const flushImageCleanup = (): void => {
    const cleanup = imageHost.cleanup();
    if (capturedTui !== undefined && cleanup.length > 0) {
      try { capturedTui.terminal.write(cleanup.join('')); } catch { /* ignore */ }
    }
  };
  pi.on('session_shutdown', () => {
    animation.clear();
    imageHost.beginShutdown();
    flushImageCleanup();
    imageHost.reset();
  });
  pi.on('session_tree', async () => {
    flushImageCleanup();
    imageHost.reset();
    await imageHost.prime();
  });

  pi.on('session_start', async (_, ctx) => {
    imageHost.resume();
    if (ctx.mode === 'tui') {
      try {
        ctx.ui.setWidget('pi-tool-ui-image-cleanup', (tui) => {
          capturedTui = tui as { terminal: { write(data: string): void } };
          return { render: () => [], invalidate() {} };
        });
      } catch { /* ignore */ }
    }
    animation.clear();
    imageHost.reset();
    const settings = pi.getSettings() as Settings;
    terminalImages = settings.terminal?.images;
    terminalShowImages = settings.terminal?.showImages;
    if (existsSync(join(agentDir(), 'extensions/hashline-diff'))) {
      config = cloneDefaultConfig();
      if (!announced) {
        announced = true;
        ctx.ui.notify('toolUi: 检测到旧 hashline-diff，已禁用 tool-ui；移除旧扩展并重启后再启用', 'warning');
      }
      return;
    }
    const result = mapLegacyConfig({
      toolUi: settings.toolUi,
      editDiff: settings.editDiff,
      envHashline: process.env.PI_HASHLINE_DIFF,
    });
    config = result.config;
    await imageHost.prime();
    if (!announced && result.diagnostics.length > 0) {
      announced = true;
      for (const item of result.diagnostics) ctx.ui.notify(`toolUi: ${item}`, 'warning');
    }
  });

  pi.registerCommand('tool-ui-migrate', {
    description: 'Dry-run or apply one-time migration from hashline-diff settings',
    handler: async (args, ctx) => {
      const settings = pi.getSettings() as Settings;
      const action = args.trim().toLowerCase();
      if (settings.toolUi !== undefined && action !== 'force') {
        ctx.ui.notify('toolUi 已配置；如需覆盖请执行 /tool-ui-migrate force', 'warning');
        return;
      }
      const result = mapLegacyConfig({
        toolUi: undefined,
        editDiff: settings.editDiff,
        envHashline: process.env.PI_HASHLINE_DIFF,
        legacy: true,
      });
      const report = migrationReport({
        nativeEdit: settings.editDiff?.nativeEdit,
        envHashline: process.env.PI_HASHLINE_DIFF,
        config: result.config,
      });
      if (action === '' || action === 'dry') {
        for (const line of report) ctx.ui.notify(line, 'info');
        if (action === '') ctx.ui.notify('写入请执行 /tool-ui-migrate force', 'info');
        return;
      }
      if (action !== 'force') {
        ctx.ui.notify('用法: /tool-ui-migrate | /tool-ui-migrate dry | /tool-ui-migrate force', 'warning');
        return;
      }
      const confirmed = await ctx.ui.confirm('应用 toolUi 迁移？', `${report.join('\n')}\n\n将备份并写入 settings.json`);
      if (!confirmed) return;
      try {
        const { backup } = migrateSettingsFile(join(agentDir(), 'settings.json'), result.config);
        ctx.ui.notify(`toolUi 已迁移；备份 ${backup}`, 'info');
      } catch (error) {
        ctx.ui.notify(`迁移失败: ${error instanceof Error ? error.message : String(error)}`, 'error');
      }
    },
  });

  const refreshImages = async (_args: string, ctx: { ui: { notify: (message: string, level: 'info') => void } }) => {
    imageHost.refresh();
    ctx.ui.notify('toolUi: 图片已刷新', 'info');
  };
  pi.registerCommand('refresh-images', {
    description: 'Clear and re-upload inline images after terminal or tmux changes',
    handler: refreshImages,
  });

  pi.registerToolRenderer(createResolver(() => config, {
    edit: lazyDiffFactory('edit', () => config),
    hashline: lazyDiffFactory('hashline', () => config),
    bash: lazyViewFactory('./renderers/bash.js', 'createBashFactory', () => config, { ...bashDeps, animation }),
    write: lazyViewFactory('./renderers/write.js', 'createWriteFactory', () => config, { ...uiDeps, Box }),
    read: lazyViewFactory('./renderers/read.js', 'createReadFactory', () => config, { ...uiDeps, Box, images: imageHost }),
  }) as never);
}
