import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { closeSync, existsSync, openSync, readFileSync, readSync, realpathSync, statSync } from 'node:fs';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { basename, isAbsolute, join, relative, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { pathToFileURL } from 'node:url';
import { CdpClient } from './lib/cdp.mjs';
import { BridgeError, ERR } from './lib/errors.mjs';
import { withUiLock } from './lib/lock.mjs';
import { serve } from './lib/mcp-stdio.mjs';
import { findSessionFile, listSessionFiles, threadIdFromFilename } from './lib/sessions.mjs';
import { isTurnRunning, listSidebarThreads, newConversationInProject, openThread, resolveSidebarId, typeAndSend } from './lib/ui.mjs';

const codexHome = process.env.CODEX_HOME || join(homedir(), '.codex');
const sessions = join(codexHome, 'sessions');
const require = createRequire(import.meta.url);
const uuidPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const directory = { type: 'string', description: '当前业务项目的本地绝对目录' };
const message = { type: 'string', description: '本轮子任务正文' };
const threadId = { type: 'string', description: 'Codex 会话 ID' };
const dispatchId = { type: 'string', description: '发送回执中的本轮派单 ID' };

function tool(name, description, properties = {}, optional = []) {
  const required = Object.keys(properties).filter((property) => !optional.includes(property));
  return { name, description, inputSchema: { type: 'object', properties, required } };
}

const tools = [
  tool('codex_desktop_status', '只读检测 Codex 可见桌面桥接服务与主窗口'),
  tool('codex_resolve_project', '核对同一实际目录在 Codex 应用中的项目', { directory }),
  tool('codex_threads', '列出该项目中可见的本地会话', { directory }),
  tool('codex_new', '在核对过的项目中新建可见 Codex 会话并发送子任务', { directory, message }),
  tool('codex_send', '向核对过的项目中已有的可见 Codex 会话续发任务', { directory, threadId, message }),
  tool('codex_result', '按派单 ID 读取本轮回执，未完成时继续查询相同 ID', {
    directory, threadId, dispatchId, waitSeconds: { type: 'number', minimum: 0, maximum: 45 },
  }, ['threadId', 'waitSeconds']),
];

function absoluteDirectory(path) {
  if (typeof path !== 'string' || !isAbsolute(path)) return null;
  try {
    const actual = realpathSync(path);
    return statSync(actual).isDirectory() ? actual : null;
  } catch {
    return null;
  }
}

const pathKey = (path) => process.platform === 'win32' ? path.toLowerCase() : path;
function sameDirectory(left, right) {
  const directory = absoluteDirectory(left);
  return directory !== null && pathKey(directory) === pathKey(right);
}

function parseObject(value) {
  if (typeof value === 'string') {
    try { return JSON.parse(value); } catch { return null; }
  }
  return value;
}

function sqliteRows(sql, id) {
  const filename = join(codexHome, 'state_5.sqlite');
  if (!existsSync(filename)) return [];
  let DatabaseSync;
  try {
    ({ DatabaseSync } = require('node:sqlite'));
  } catch (error) {
    // Node 22.0 through 22.12 may not expose node:sqlite without an experimental flag.
    if (error.code !== 'ERR_UNKNOWN_BUILTIN_MODULE') throw error;
  }
  try {
    if (DatabaseSync) {
      const database = new DatabaseSync(filename, { readOnly: true });
      try {
        return database.prepare(sql).all(...(id ? [id] : []));
      } finally {
        database.close();
      }
    }
    if (id && !uuidPattern.test(id)) throw new Error('Invalid thread ID.');
    const query = id ? sql.replace('?', `'${id}'`) : sql;
    const result = execFileSync('/usr/bin/sqlite3', ['-batch', '-readonly', '-json', filename, query], {
      encoding: 'utf8', timeout: 5000,
    });
    return result.trim() ? JSON.parse(result) : [];
  } catch (error) {
    const detail = String(error.stderr || error.message);
    if (/no such (table|column)/i.test(detail)) return [];
    throw new BridgeError(ERR.PROJECT_NOT_FOUND, '无法只读核对 Codex 的本机项目数据库。');
  }
}

function currentProjects() {
  const projects = new Map();
  for (const row of sqliteRows(`
    SELECT projects.id, projects.name, project_roots.position, project_roots.path
    FROM projects JOIN project_roots ON project_roots.project_id = projects.id
  `)) {
    if (!projects.has(row.id)) projects.set(row.id, { id: row.id, name: row.name, rootPaths: [] });
    projects.get(row.id).rootPaths[row.position] = row.path;
  }
  // The desktop sidebar can retain the UUID used to create a migrated app-server project.
  for (const row of sqliteRows('SELECT key, project_id FROM project_idempotency_keys')) {
    const project = projects.get(row.project_id);
    if (project && uuidPattern.test(row.key) && !projects.has(row.key)) {
      (project.sidebarIds ??= []).push(row.key);
    }
  }
  return [...projects.values()];
}

export function resolveProject(path, state, appServerProjects = []) {
  const actual = absoluteDirectory(path);
  if (!actual) throw new BridgeError(ERR.INVALID_ARGS, 'directory 必须是实际存在的本地绝对目录。');

  const legacy = Object.entries(parseObject(state['local-projects']) || {})
    .map(([id, value]) => ({ ...parseObject(value), key: id }));
  const current = appServerProjects.some((project) => project.rootPaths.some((root) => sameDirectory(root, actual)));
  const projects = current ? appServerProjects : legacy;
  const primary = projects.filter((p) => sameDirectory(p.rootPaths?.[0], actual));
  const secondary = projects.some((p) => Array.isArray(p.rootPaths)
    && p.rootPaths.slice(1).some((root) => sameDirectory(root, actual)));
  if (primary.length !== 1 || secondary || !primary[0].name) {
    throw new BridgeError(ERR.PROJECT_NOT_FOUND,
      primary.length > 1 || secondary
        ? '该目录属于多个 Codex 项目或仅为附加目录。请在 Codex 打开独立项目再派单。'
        : 'Codex 桌面尚未打开该目录。请在 Codex 中打开同一目录再派单。',
      { directory: actual, ambiguous: primary.length > 1 || secondary });
  }
  return {
    matched: true, directory: actual, projectId: primary[0].id || primary[0].key,
    projectName: primary[0].name, ...(primary[0].sidebarIds && { sidebarIds: primary[0].sidebarIds }),
    ...(current ? { registry: 'app-server' } : {}),
  };
}

function readState() {
  try {
    return JSON.parse(readFileSync(join(codexHome, '.codex-global-state.json'), 'utf8'));
  } catch (error) {
    if (error.code === 'ENOENT') return {};
    throw new BridgeError(ERR.PROJECT_NOT_FOUND, '无法读取 Codex 项目列表。请先启动 Codex 并打开业务目录。');
  }
}

function sessionDirectory(file) {
  const descriptor = openSync(file, 'r');
  try {
    const buffer = Buffer.alloc(64 * 1024);
    const bytes = readSync(descriptor, buffer);
    const end = buffer.subarray(0, bytes).indexOf(10);
    if (end < 0) return null;
    const row = JSON.parse(buffer.toString('utf8', 0, end));
    const meta = row.payload;
    if (row.type !== 'session_meta' || meta?.parent_thread_id || meta?.source?.subagent) return null;
    return meta?.cwd;
  } finally {
    closeSync(descriptor);
  }
}

function checkedThread(state, project, id) {
  const legacy = parseObject(state['thread-project-assignments']?.[id]);
  const [entry] = project.registry === 'app-server'
    ? sqliteRows('SELECT cwd, project_id FROM threads WHERE id = ?', id)
    : [];
  const assigned = entry?.project_id || legacy?.projectId;
  const sameProject = assigned === project.projectId || project.sidebarIds?.includes(assigned);
  const sameUnassignedDirectory = !assigned && entry && sameDirectory(entry.cwd, project.directory);
  if (!(sameProject || sameUnassignedDirectory)) {
    throw new BridgeError(ERR.THREAD_NOT_FOUND, '该会话不在已核对的 Codex 项目中。');
  }
  if (entry && !sameDirectory(entry.cwd, project.directory)) {
    throw new BridgeError(ERR.THREAD_NOT_FOUND, '该会话的工作目录与派单目录不一致。');
  }
  const file = findSessionFile(sessions, id);
  if (!sameDirectory(sessionDirectory(file), project.directory)) {
    throw new BridgeError(ERR.THREAD_NOT_FOUND, '该会话的工作目录与派单目录不一致。');
  }
  return { file, assigned: Boolean(sameProject) };
}

const receiptMarker = (id) => `[team-desktop-dispatch:${id}]`;

export function parseReceipt(text, dispatchId) {
  const marker = receiptMarker(dispatchId);
  let matched = false;
  let status = 'running';
  let response = '';
  let turnId;
  for (const line of text.split('\n')) {
    if (!line.trim()) continue;
    let event;
    try { event = JSON.parse(line); } catch { continue; }
    const p = event?.payload || {};
    if (event?.type === 'response_item' && p.type === 'message') {
      const body = Array.isArray(p.content) ? p.content.map((item) => item?.text || '').join('\n') : '';
      if (p.role === 'user' && body.split('\n').some((line) => line.trim() === marker)) matched = true;
      if (matched && p.role === 'assistant' && p.phase === 'final_answer') response = body;
      continue;
    }
    if (event?.type !== 'event_msg') continue;
    if (p.type === 'task_started') {
      if (matched && turnId && p.turn_id !== turnId) break;
      turnId = p.turn_id;
      continue;
    }
    if (p.type === 'user_message') {
      if (typeof p.message === 'string' && p.message.split('\n').some((line) => line.trim() === marker)) matched = true;
      continue;
    }
    if (!matched || (p.turn_id && turnId && p.turn_id !== turnId)) continue;
    if (p.type === 'agent_message' && p.phase === 'final_answer') response = String(p.message || '');
    if (p.type === 'task_complete') {
      response = p.last_agent_message || response;
      status = response ? 'done' : 'result_pending';
      break;
    }
    if (p.type === 'turn_aborted') {
      status = 'aborted';
      break;
    }
  }
  return { matched, status, response };
}

function findDispatch(project, id, since = 0) {
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  const recent = [...listSessionFiles(sessions), ...listSessionFiles(sessions, yesterday)];
  // ponytail: recent files only for a missing receipt. Once identified, use its thread ID.
  for (const file of recent) {
    try {
      if (statSync(file).mtimeMs < since || !sameDirectory(sessionDirectory(file), project.directory)) continue;
      if (parseReceipt(readFileSync(file, 'utf8'), id).matched) return file;
    } catch (error) {
      if (error?.code !== 'ENOENT') throw error;
    }
  }
  return null;
}

const uiOptions = {
  onTimeout: () => new BridgeError(ERR.TURN_RUNNING, '另一条派单正在操作 Codex。原消息未发送，请稍后重试。'),
};

async function withDesktop(operation) {
  const cdp = await CdpClient.connect();
  try { return await operation(cdp); } finally { cdp.close(); }
}

function resultFor(file, id) {
  const receipt = parseReceipt(readFileSync(file, 'utf8'), id);
  return {
    threadId: threadIdFromFilename(basename(file)),
    dispatchId: id,
    ...receipt,
  };
}

async function send(input, reuse) {
  const id = randomUUID();
  const decorated = `${input.message.trim()}\n\n${receiptMarker(id)}`;
  return withUiLock(async () => {
    const state = readState();
    const project = resolveProject(input.directory, state, currentProjects());
    const existing = reuse && checkedThread(state, project, input.threadId);
    return withDesktop(async (cdp) => {
      const sidebarId = await resolveSidebarId(cdp, project.projectId, project.sidebarIds);
      if (reuse) await openThread(cdp, input.threadId, sidebarId, !existing.assigned);
      else await newConversationInProject(cdp, project.projectName, sidebarId);
      if ((await isTurnRunning(cdp)).running) {
        throw new BridgeError(ERR.TURN_RUNNING, '目标会话仍在运行或未能确认空闲。原消息未发送。');
      }
      const sentAt = new Date().toISOString();
      await typeAndSend(cdp, decorated);
      if (reuse) return { threadId: input.threadId, dispatchId: id, sentAt };
      // If the app recorded the send but the session is still being written, keep the receipt.
      const file = findDispatch(project, id, Date.parse(sentAt));
      return {
        threadId: file ? threadIdFromFilename(basename(file)) : null,
        dispatchId: id,
        sentAt,
        ...(file ? {} : { warning: '消息已提交。带原派单 ID 查询结果即可定位新会话，请勿重发。' }),
      };
    });
  }, uiOptions);
}

async function receive(input) {
  const deadline = Date.now() + (input.waitSeconds || 0) * 1000;
  while (true) {
    const state = readState();
    const project = resolveProject(input.directory, state, currentProjects());
    const file = input.threadId
      ? checkedThread(state, project, input.threadId).file
      : findDispatch(project, input.dispatchId);
    const receipt = file && resultFor(file, input.dispatchId);
    if (receipt?.matched && ['done', 'aborted'].includes(receipt.status)) return receipt;
    const remaining = deadline - Date.now();
    if (remaining <= 0) return receipt || { dispatchId: input.dispatchId, status: 'awaiting_receipt' };
    await delay(Math.min(1000, remaining));
  }
}

async function listThreads(input) {
  const state = readState();
  const project = resolveProject(input.directory, state, currentProjects());
  const rows = await withDesktop(listSidebarThreads);
  return rows.filter(({ threadId: id }) => {
    try { checkedThread(state, project, id); return true; } catch { return false; }
  });
}

async function callTool(name, input) {
  const schema = tools.find((item) => item.name === name)?.inputSchema;
  if (!schema) throw new BridgeError(ERR.UNKNOWN_TOOL, '未知工具。');
  if (!input || typeof input !== 'object' || Array.isArray(input)) {
    throw new BridgeError(ERR.INVALID_ARGS, '工具参数必须为对象。');
  }
  if (Object.keys(input).some((key) => !(key in schema.properties))
      || schema.required.some((key) => typeof input[key] !== 'string' || !input[key].trim())
      || (input.message !== undefined && input.message.length > 100_000)
      || ['threadId', 'dispatchId'].some((key) => input[key] !== undefined && !uuidPattern.test(input[key]))
      || (input.waitSeconds !== undefined && (!Number.isFinite(input.waitSeconds)
          || input.waitSeconds < 0 || input.waitSeconds > 45))) {
    throw new BridgeError(ERR.INVALID_ARGS, '派单参数无效。请检查工作目录、消息、会话 ID、派单 ID 或等待时间。');
  }
  switch (name) {
    case 'codex_desktop_status': return withDesktop(async () => ({ ready: true, transport: 'local_loopback' }));
    case 'codex_resolve_project': return resolveProject(input.directory, readState(), currentProjects());
    case 'codex_threads': return listThreads(input);
    case 'codex_new': return send(input, false);
    case 'codex_send': return send(input, true);
    case 'codex_result': return receive(input);
  }
}

async function dispatch(name, input) {
  try {
    return { content: [{ type: 'text', text: JSON.stringify(await callTool(name, input)) }] };
  } catch (error) {
    const details = error instanceof BridgeError ? error.toJSON()
      : { code: ERR.INTERNAL, message: error.message };
    return { isError: true, content: [{ type: 'text', text: JSON.stringify(details) }] };
  }
}

if (process.argv[1] && pathToFileURL(realpathSync(resolve(process.argv[1]))).href === import.meta.url) {
  await serve({ name: 'team-codex-desktop', version: '1.0.0', tools, callTool: dispatch });
}
