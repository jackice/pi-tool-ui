import { describe, expect, test } from 'vitest';

import { DEFAULT_CONFIG, mapLegacyConfig, parseToolUiConfig } from '../../src/config.js';

describe('默认配置', () => {
  test('全新安装全部关闭', () => {
    const result = mapLegacyConfig({});
    expect(result.config).toEqual(DEFAULT_CONFIG);
    expect(result.config.enabled).toBe(false);
    expect(Object.values(result.config.tools).every((tool) => !tool.enabled)).toBe(true);
  });
});

describe('旧配置映射', () => {
  test('nativeEdit 与 Hashline 默认开启映射为逻辑或', () => {
    const result = mapLegacyConfig({ editDiff: { nativeEdit: true } });
    expect(result.source).toBe('legacy');
    expect(result.config.tools.edit.enabled).toBe(true);
    expect(result.config.tools.hashline.enabled).toBe(true);
    expect(result.config.enabled).toBe(true);
    expect(result.config.tools.bash.enabled).toBe(false);
  });

  test('PI_HASHLINE_DIFF=0 只关闭 Hashline', () => {
    const result = mapLegacyConfig({ editDiff: { nativeEdit: true }, envHashline: '0' });
    expect(result.config.tools.edit.enabled).toBe(true);
    expect(result.config.tools.hashline.enabled).toBe(false);
    expect(result.config.enabled).toBe(true);
  });

  test('两个来源都关闭时全局开关为 false', () => {
    const result = mapLegacyConfig({ envHashline: '0' });
    expect(result.config.tools.edit.enabled).toBe(false);
    expect(result.config.tools.hashline.enabled).toBe(false);
    expect(result.config.enabled).toBe(false);
  });

  test('显式迁移上下文在无旧键时保留 Hashline 默认', () => {
    const result = mapLegacyConfig({ legacy: true });
    expect(result.source).toBe('legacy');
    expect(result.config.tools.hashline.enabled).toBe(true);
    expect(result.config.tools.edit.enabled).toBe(false);
    expect(result.config.enabled).toBe(true);
  });

  test('nativeEdit 非严格 true 不启用 Edit', () => {
    const result = mapLegacyConfig({ editDiff: { nativeEdit: 'true' } });
    expect(result.config.tools.edit.enabled).toBe(false);
  });
});

describe('新配置校验', () => {
  test('已有 toolUi 优先并报告与旧配置冲突', () => {
    const result = mapLegacyConfig({
      toolUi: { enabled: true, tools: { edit: { enabled: false }, hashline: { enabled: true } } },
      editDiff: { nativeEdit: true },
    });
    expect(result.source).toBe('new');
    expect(result.config.tools.edit.enabled).toBe(false);
    expect(result.config.tools.hashline.enabled).toBe(true);
    expect(result.diagnostics.some((item) => item.includes('edit'))).toBe(true);
  });

  test('顶层类型无效则全部关闭', () => {
    const diagnostics: string[] = [];
    const config = parseToolUiConfig({ enabled: 'yes', tools: { edit: { enabled: true } } }, diagnostics);
    expect(config.enabled).toBe(false);
    expect(config.tools.edit.enabled).toBe(false);
    expect(diagnostics).toHaveLength(1);
    expect(parseToolUiConfig('yes', []).enabled).toBe(false);
  });

  test('未知键拒绝对应工具但保留其他工具', () => {
    const diagnostics: string[] = [];
    const config = parseToolUiConfig({
      enabled: true,
      tools: { edit: { enabled: true, mystery: 1 }, hashline: { enabled: true } },
    }, diagnostics);
    expect(config.tools.edit.enabled).toBe(false);
    expect(config.tools.hashline.enabled).toBe(true);
    expect(diagnostics).toHaveLength(1);
  });

  test('preview 必须是 1..100 的有限整数', () => {
    const diagnostics: string[] = [];
    const config = parseToolUiConfig({
      tools: {
        bash: { enabled: true, output: { previewRows: 101 } },
        write: { enabled: true, previewLines: 0 },
        read: { enabled: true, previewLines: 1.5 },
      },
    }, diagnostics);
    expect(config.tools.bash.enabled).toBe(false);
    expect(config.tools.write.enabled).toBe(false);
    expect(config.tools.read.enabled).toBe(false);
    expect(diagnostics).toHaveLength(3);
  });

  test('缺省字段使用冻结默认值且不做字符串转换', () => {
    const config = parseToolUiConfig({ tools: { bash: { enabled: true } } }, []);
    expect(config.tools.bash).toEqual({
      enabled: true,
      layout: 'legacy',
      runningAnimation: false,
      command: { highlight: true, previewRows: 6 },
      output: { previewRows: 12, ansi: true, showTruncation: true, showFullOutputPath: true },
      showDuration: true,
      showCwd: false,
      stableStreamingViewport: false,
      streamingViewportRows: 12,
      cardFirst: true,
    });
  });
});

describe('layout 配置', () => {
  test('缺省 legacy，显式 omp 只影响该工具', () => {
    const config = parseToolUiConfig({
      tools: { bash: { enabled: true, layout: 'omp' }, read: { enabled: true } },
    }, []);
    expect(config.tools.bash.layout).toBe('omp');
    expect(config.tools.read.layout).toBe('legacy');
    expect(config.tools.write.layout).toBe('legacy');
    expect(config.tools.edit.layout).toBe('legacy');
    expect(DEFAULT_CONFIG.tools.hashline.layout).toBe('legacy');
  });

  test('无效 layout 关闭该工具并给出诊断，不影响其他工具', () => {
    const diagnostics: string[] = [];
    const config = parseToolUiConfig({
      tools: { bash: { enabled: true, layout: 'fancy' }, read: { enabled: true, layout: 'omp' } },
    }, diagnostics);
    expect(config.tools.bash.enabled).toBe(false);
    expect(config.tools.read.layout).toBe('omp');
    expect(diagnostics.some((item) => item.includes('bash'))).toBe(true);
  });
});

describe('Write 稳定视口配置', () => {
  test('默认开启且容量为 12', () => {
    expect(DEFAULT_CONFIG.tools.write.stableStreamingViewport).toBe(true);
    expect(DEFAULT_CONFIG.tools.write.streamingViewportRows).toBe(12);
  });

  test('接受 boolean 与 2..100 整数', () => {
    const diagnostics: string[] = [];
    const config = parseToolUiConfig({
      enabled: true,
      tools: { write: { enabled: true, stableStreamingViewport: false, streamingViewportRows: 2 } },
    }, diagnostics);
    expect(diagnostics).toEqual([]);
    expect(config.tools.write.stableStreamingViewport).toBe(false);
    expect(config.tools.write.streamingViewportRows).toBe(2);

    const large = parseToolUiConfig({
      enabled: true,
      tools: { write: { enabled: true, stableStreamingViewport: true, streamingViewportRows: 100 } },
    }, []);
    expect(large.tools.write.streamingViewportRows).toBe(100);
  });

  test('非法容量关闭 Write 并给一次诊断，不静默改写', () => {
    for (const rows of [1, 101, 2.5, '12', null]) {
      const diagnostics: string[] = [];
      const config = parseToolUiConfig({
        enabled: true,
        tools: { write: { enabled: true, streamingViewportRows: rows } },
      }, diagnostics);
      expect(config.tools.write.enabled).toBe(false);
      expect(diagnostics).toEqual(['toolUi.tools.write 配置无效，已关闭该工具']);
    }
  });

  test('旧配置缺省新字段保持开启', () => {
    const config = parseToolUiConfig({
      enabled: true,
      tools: { write: { enabled: true, layout: 'omp', maxPreviewRows: 1 } },
    }, []);
    expect(config.tools.write.stableStreamingViewport).toBe(true);
    expect(config.tools.write.streamingViewportRows).toBe(12);
    expect(config.tools.write.maxPreviewRows).toBe(1);
  });
});

describe('Card First 配置', () => {
  test('Write/Bash 默认开启，可独立关闭且 legacy 忽略', () => {
    expect(DEFAULT_CONFIG.tools.write.cardFirst).toBe(true);
    expect(DEFAULT_CONFIG.tools.bash.cardFirst).toBe(true);
    const diagnostics: string[] = [];
    const config = parseToolUiConfig({
      enabled: true,
      tools: {
        write: { enabled: true, cardFirst: false },
        bash: { enabled: true, cardFirst: false },
      },
    }, diagnostics);
    expect(diagnostics).toEqual([]);
    expect(config.tools.write.cardFirst).toBe(false);
    expect(config.tools.bash.cardFirst).toBe(false);

    const invalid = parseToolUiConfig({
      enabled: true,
      tools: { write: { enabled: true, cardFirst: 'yes' } },
    }, []);
    expect(invalid.tools.write.enabled).toBe(false);
  });
});

describe('Bash 稳定视口配置', () => {
  test('已启用的 OMP Bash 默认动画，支持显式关闭和 ASCII', () => {
    const configure = (runningAnimation?: unknown) => parseToolUiConfig({
      enabled: true,
      tools: { bash: { enabled: true, layout: 'omp', ...(runningAnimation === undefined ? {} : { runningAnimation }) } },
    }, []).tools.bash;
    expect(configure().runningAnimation).toBe(true);
    expect(configure(false).runningAnimation).toBe(false);
    expect(configure('ascii').runningAnimation).toBe('ascii');
    expect(configure('yes').enabled).toBe(false);
  });
  test('默认关闭并进行容量校验', () => {
    expect(DEFAULT_CONFIG.tools.bash.stableStreamingViewport).toBe(false);
    expect(DEFAULT_CONFIG.tools.bash.streamingViewportRows).toBe(12);
    const diagnostics: string[] = [];
    const config = parseToolUiConfig({
      enabled: true,
      tools: { bash: { enabled: true, stableStreamingViewport: true, streamingViewportRows: 20 } },
    }, diagnostics);
    expect(diagnostics).toEqual([]);
    expect(config.tools.bash.stableStreamingViewport).toBe(true);
    expect(config.tools.bash.streamingViewportRows).toBe(20);

    const invalid = parseToolUiConfig({
      enabled: true,
      tools: { bash: { enabled: true, streamingViewportRows: 1 } },
    }, []);
    expect(invalid.tools.bash.enabled).toBe(false);
  });
});

describe('images 配置', () => {
  test('默认关闭且宽高为 60/20', () => {
    expect(DEFAULT_CONFIG.images).toEqual({ enabled: false, maxWidthCells: 60, maxHeightCells: 20 });
  });

  test('接受合法 images 配置', () => {
    const diagnostics: string[] = [];
    const config = parseToolUiConfig({ images: { enabled: true, maxWidthCells: 40, maxHeightCells: 12 } }, diagnostics);
    expect(config.images).toEqual({ enabled: true, maxWidthCells: 40, maxHeightCells: 12 });
    expect(diagnostics).toEqual([]);
  });

  test('非法 images 只关闭图片并诊断', () => {
    const diagnostics: string[] = [];
    const config = parseToolUiConfig({ enabled: true, images: { enabled: true, maxWidthCells: 0 } }, diagnostics);
    expect(config.images.enabled).toBe(false);
    expect(config.enabled).toBe(true);
    expect(diagnostics.some((item) => item.includes('images'))).toBe(true);
  });
});
