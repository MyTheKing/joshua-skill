import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { CdpClient, CDP_PORT } from './lib/cdp.mjs';

function run(command, args) {
  const result = spawnSync(command, args, { encoding: 'utf8', timeout: 5000 });
  if (result.error) throw result.error;
  return result;
}

function findCodex() {
  for (const root of [join(homedir(), 'Applications'), '/Applications']) {
    for (const name of ['Codex.app', 'ChatGPT.app']) {
      const app = join(root, name);
      const info = join(app, 'Contents', 'Info.plist');
      if (!existsSync(info)) continue;
      const bundle = run('/usr/libexec/PlistBuddy', ['-c', 'Print CFBundleIdentifier', info]);
      if (bundle.status === 0 && bundle.stdout.trim() === 'com.openai.codex') return app;
    }
  }
  throw new Error('没有找到 Codex 应用。请将官方客户端安装到用户或系统的 Applications 目录。');
}

async function ready() {
  try {
    const desktop = await CdpClient.connect();
    desktop.close();
    return true;
  } catch (error) {
    if (error.details?.reason !== 'not_listening') throw error;
    return false;
  }
}

async function main(args) {
  if (args.length !== 1 || args[0] !== '--enable-loopback') {
    throw new Error('用法：保存草稿并手动退出 Codex 后，使用 --enable-loopback 启动本机桌面桥。');
  }
  if (process.platform !== 'darwin') throw new Error('此桌面启动器支持 macOS。');
  if (await ready()) {
    console.log('Codex 桌面桥已就绪。');
    return;
  }
  const processes = run('/bin/ps', ['-ax', '-o', 'comm=']);
  if (processes.status !== 0) throw new Error('无法核对 Codex 是否已退出，已停止启动。');
  const appRunning = processes.stdout.split('\n').some((entry) =>
    /\/(?:Codex|ChatGPT)\.app\/Contents\/MacOS\/[^/]+$/.test(entry.trim()));
  if (appRunning) throw new Error('Codex 或 ChatGPT 仍在运行。请保存草稿并退出，再执行本命令。');
  const app = findCodex();
  const opened = run('/usr/bin/open', ['-a', app, '--args',
    '--remote-debugging-address=127.0.0.1', `--remote-debugging-port=${CDP_PORT}`]);
  if (opened.status !== 0) throw new Error(opened.stderr.trim() || '无法启动 Codex 应用。');
  let lastError;
  for (let attempt = 0; attempt < 16; attempt += 1) {
    try {
      if (await ready()) {
        console.log('Codex 桌面桥已就绪。');
        return;
      }
    } catch (error) {
      if (error.code !== 'NO_TARGET') throw error;
      lastError = error;
    }
    await delay(500);
  }
  throw new Error(lastError?.message || 'Codex 已启动，但本机桥接服务未监听。请检查客户端版本和主窗口。');
}

try {
  await main(process.argv.slice(2));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
