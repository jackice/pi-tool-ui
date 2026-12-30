import { chmodSync, mkdtempSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { describe, expect, test } from 'vitest';

import { DEFAULT_CONFIG } from '../../src/config.js';
import { migrateSettingsFile, migrationReport } from '../../src/migration.js';

function settingsFile(content: object): string {
  const dir = mkdtempSync(join(tmpdir(), 'pi-tool-ui-migrate-'));
  const path = join(dir, 'settings.json');
  writeFileSync(path, JSON.stringify(content, null, 2));
  return path;
}

describe('迁移报告', () => {
  test('记录 schema、源值与目标值', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    config.tools.hashline.enabled = true;
    const lines = migrationReport({ nativeEdit: 'true', envHashline: undefined, config });
    expect(lines[0]).toBe('schema: v1');
    expect(lines.join('\n')).toContain('editDiff.nativeEdit="true"');
    expect(lines.join('\n')).toContain('PI_HASHLINE_DIFF=unset');
    expect(lines.join('\n')).toContain('hashline=true');
  });
});

describe('一次性迁移', () => {
  test('保留其他配置并写入 toolUi 与备份', () => {
    const path = settingsFile({ theme: 'dark', editDiff: { nativeEdit: true } });
    const original = readFileSync(path, 'utf8');
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    config.tools.edit.enabled = true;
    const result = migrateSettingsFile(path, config, 1234);
    const written = JSON.parse(readFileSync(path, 'utf8'));
    expect(written.theme).toBe('dark');
    expect(written.editDiff).toEqual({ nativeEdit: true });
    expect(written.toolUi.tools.edit.enabled).toBe(true);
    expect(readFileSync(result.backup, 'utf8')).toBe(original);
  });

  test('无效 JSON 不覆盖原文件', () => {
    const path = settingsFile({});
    writeFileSync(path, '{oops');
    expect(() => migrateSettingsFile(path, structuredClone(DEFAULT_CONFIG))).toThrow();
    expect(readFileSync(path, 'utf8')).toBe('{oops');
  });

  test('迁移后保留原文件权限', () => {
    const path = settingsFile({ theme: 'dark' });
    chmodSync(path, 0o600);
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    migrateSettingsFile(path, config, 2001);
    expect(statSync(path).mode & 0o777).toBe(0o600);
  });

  test('临时文件已存在时独占创建失败且不覆盖', () => {
    const path = settingsFile({ theme: 'dark' });
    const temp = `${path}.tmp-2002`;
    writeFileSync(temp, 'sentinel');
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    expect(() => migrateSettingsFile(path, config, 2002)).toThrow();
    expect(readFileSync(temp, 'utf8')).toBe('sentinel');
    expect(JSON.parse(readFileSync(path, 'utf8'))).toEqual({ theme: 'dark' });
  });
});
