import { closeSync, copyFileSync, fchmodSync, openSync, readFileSync, renameSync, rmSync, statSync, writeFileSync } from 'node:fs';

import type { ToolUiConfig } from './config.js';
import { isRecord } from './guards.js';

export interface MigrationResult {
  backup: string;
}

export function migrationReport(input: { nativeEdit: unknown; envHashline: string | undefined; config: ToolUiConfig }): string[] {
  const raw = (value: unknown): string => (value === undefined ? 'unset' : JSON.stringify(value));
  return [
    'schema: v1',
    `source: editDiff.nativeEdit=${raw(input.nativeEdit)}`,
    `source: PI_HASHLINE_DIFF=${raw(input.envHashline)}`,
    `target: edit=${input.config.tools.edit.enabled} · hashline=${input.config.tools.hashline.enabled} · enabled=${input.config.enabled}`,
  ];
}

export function migrateSettingsFile(path: string, config: ToolUiConfig, stamp = Date.now()): MigrationResult {
  const original = readFileSync(path, 'utf8');
  const parsed: unknown = JSON.parse(original);
  if (!isRecord(parsed)) throw new Error('settings.json 顶层不是对象');
  const fileMode = statSync(path).mode & 0o7777;
  const backup = `${path}.bak-${stamp}`;
  copyFileSync(path, backup);
  const temporary = `${path}.tmp-${stamp}`;
  let fd: number | undefined;
  let created = false;
  try {
    fd = openSync(temporary, 'wx', fileMode);
    created = true;
    fchmodSync(fd, fileMode);
    writeFileSync(fd, `${JSON.stringify({ ...parsed, toolUi: config }, null, 2)}\n`);
    closeSync(fd);
    fd = undefined;
    renameSync(temporary, path);
    created = false;
  } finally {
    if (fd !== undefined) {
      try {
        closeSync(fd);
      } catch {
        // 写入失败后的关闭错误不覆盖原始异常。
      }
    }
    if (created) rmSync(temporary, { force: true });
  }
  return { backup };
}
