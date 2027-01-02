// The control page of the toolchain inside VS Code, with its tests in the Testing view and F5 to play.
// All work is done by amiga.py. This file only talks to its control page.
const vscode = require('vscode')
const { spawn } = require('child_process')
const fs = require('fs')
const path = require('path')

const sleep = ms => new Promise(done => setTimeout(done, ms))
let place, output, problems, tests, page, results, starting, address, withSource
let users = 0, watching = false, shown = {}
const heard = new vscode.EventEmitter()            // tells the newest state of the control page

function activate(context) {
  place = JSON.parse(fs.readFileSync(path.join(context.extensionPath, 'place.json'), 'utf8'))
  output = vscode.window.createOutputChannel('AMOS with WinUAE')
  problems = vscode.languages.createDiagnosticCollection('amos-winuae')
  const play = { type: 'amos', request: 'launch', name: 'Run in WinUAE' }
  const command = (name, what) => vscode.commands.registerCommand('amosWinuae.' + name, () => what().catch(tell))
  context.subscriptions.push(output, problems, heard, heard.event(findErrors),
    command('page', showPage),
    command('play', async () => { await vscode.debug.startDebugging(vscode.workspace.workspaceFolders?.[0], play) }),
    command('choose', async () => {
      const folder = vscode.workspace.workspaceFolders?.[0]
      const chosen = await vscode.window.showQuickPick((await choices(folder)).map(config => ({ label: config.name, config })), { placeHolder: 'Where do you want to run it?' })
      if (chosen) await vscode.debug.startDebugging(folder, chosen.config)
    }),
    ...['build', 'disk', 'card', 'lha', 'adf', 'whdload', 'edit', 'indent'].map(name => command(name, async () => { const saved = await saveFor(name); await showPage(); await ask('start', { name, saved }) })),
    vscode.debug.registerDebugConfigurationProvider('amos', {
      provideDebugConfigurations: () => [play],
      resolveDebugConfiguration: (_, config) => config.type ? config : play      // F5 without launch.json
    }),
    vscode.debug.registerDebugConfigurationProvider('amos', { provideDebugConfigurations: choices }, vscode.DebugConfigurationProviderTriggerKind.Dynamic),
    vscode.debug.registerDebugAdapterDescriptorFactory('amos', {
      createDebugAdapterDescriptor: session => new vscode.DebugAdapterInlineImplementation(new Player(session.configuration))
    }))
  vscode.workspace.findFiles('**/*.{asc,ASC}', undefined, 1).then(found => {
    if (!found.length) return
    withSource = vscode.workspace.getWorkspaceFolder(found[0])?.uri.fsPath
    begin(context)
  })
  return { heard: heard.event }
}

// What the list in Run and Debug offers: every hardware profile, with and without a video
async function choices(folder) {
  if (!folder) return []                           // VS Code also asks without a folder: that would show all twice
  const { machines, machine } = await ask('state')
  return [machine, ...machines.filter(name => name !== machine)].flatMap(name => [false, true].map(record => (
    { type: 'amos', request: 'launch', name: `Run on ${name}${record ? ' with video' : ''}`, machine: name, record })))
}

// Only in a project with AMOS source
function begin(context) {
  vscode.commands.executeCommand('setContext', 'amosWinuae.project', true)
  const bar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left)
  bar.text = '$(dashboard) AMOS'; bar.tooltip = 'Open the AMOS control page'; bar.command = 'amosWinuae.page'; bar.show()
  tests = vscode.tests.createTestController('amosWinuae', 'AMOS in WinUAE')
  tests.resolveHandler = async item => { if (!item) await ask('state').then(listTests).catch(tell) }
  tests.refreshHandler = () => ask('state').then(listTests).catch(tell)
  tests.createRunProfile('Test in WinUAE', vscode.TestRunProfileKind.Run, runTests, true)
  context.subscriptions.push(bar, tests, heard.event(listTests))
}

function tell(error) { vscode.window.showErrorMessage(`AMOS: ${error.message}`) }

// Save only what a button uses: the source, and for a disk also open files in the program drawer. Returns their names.
async function saveFor(name, test) {
  const state = await ask('state')
  if (!state.save || !['build', 'indent', 'edit', 'play', 'test', 'disk', 'card', 'lha', 'adf', 'whdload'].includes(name)) return []
  if (name === 'test' && state.tests.find(one => one.name === test)?.kind === 'floppy') return []   // it only uses the floppy image
  const low = file => path.resolve(file).toLowerCase(), folders = ['build', 'indent'].includes(name) ? [] : state.save.folders.map(folder => low(folder) + path.sep)
  const names = []
  for (const document of vscode.workspace.textDocuments) {
    if (!document.isDirty || document.uri.scheme !== 'file') continue
    const file = low(document.uri.fsPath)
    if (file !== low(state.save.source) && !folders.some(folder => file.startsWith(folder))) continue
    if (!await document.save()) throw new Error(`${path.basename(document.uri.fsPath)} could not be saved`)
    names.push(path.basename(document.uri.fsPath))
  }
  return names
}

// --- The control page as a server

function toolchain() {
  const own = vscode.workspace.getConfiguration('amosWinuae')
  return { folder: own.get('folder') || place.folder, python: own.get('python') || place.python }
}

// The folder that is open. With more than one: the first with settings, or else the first with a program.
function project() {
  const folders = (vscode.workspace.workspaceFolders || []).map(one => one.uri.fsPath)
  return folders.find(one => fs.existsSync(path.join(one, 'local', 'project_settings.toml'))) || withSource || folders[0]
}

async function startPage() {
  const { folder, python } = toolchain(), script = path.join(folder, 'amiga.py')
  if (!fs.existsSync(script)) throw new Error(`the toolchain is not in ${folder}. Set the folder in the settings, under "AMOS with WinUAE".`)
  let said = '', ended = false
  const mine = project()
  const child = spawn(python, ['-u', script, ...(mine ? ['--project', mine] : []), 'page', '--no-browser'], { cwd: folder, windowsHide: true, detached: true, stdio: ['ignore', 'pipe', 'pipe'] })
  for (const stream of [child.stdout, child.stderr]) stream.on('data', data => { said += data })
  child.on('error', error => { said += error.message; ended = true })
  child.on('exit', () => { ended = true })
  child.unref()
  for (let i = 0; i < 60; i++) {
    await sleep(250)
    const found = /http:\/\/127\.0\.0\.1:\d+\/[\w-]+\//.exec(said)     // it says its address, also when it was open already
    if (found) return found[0]
    if (ended) break
  }
  throw new Error(`the control page did not start. ${said}`)
}

async function ask(name, data) {
  for (let again = false; ; again = true) {
    if (!address) {
      starting ??= startPage().finally(() => { starting = undefined })
      address = await starting
    }
    let answer
    try { answer = await fetch(address + name, data ? { method: 'POST', body: JSON.stringify(data) } : {}) } catch (error) {
      address = undefined                          // it stops by itself after some quiet minutes
      if (again) throw error
      continue
    }
    const result = await answer.json()
    if (!answer.ok) throw new Error(result.error)
    return result
  }
}

// Look every second, but only as long as somebody needs it
async function watch() {
  users++
  if (watching) return
  watching = true
  while (users > 0) {
    try { heard.fire(await ask('state')) } catch (error) { output.appendLine(error.message) }
    await sleep(1000)
  }
  watching = false
}

// Wait for the end of one command, and pass on what it says
async function follow(number, say) {
  let at = 0
  while (true) {
    const state = await ask('state'), job = Object.values(state.jobs).find(job => job.number === number)
    if (!job) throw new Error('another command took its place')
    for (; at < job.lines.length; at++) say(job.lines[at])
    if (job.code !== null) { findErrors(state); return { state, job } }
    await sleep(500)
  }
}

// Errors with a line go to the Problems list
function findErrors(state) {
  for (const [name, job] of Object.entries(state.jobs)) {
    const now = `${job.number} ${job.lines.length} ${job.code}`
    if (shown[name] === now) continue
    shown[name] = now
    const found = new Map()
    for (const line of job.lines) {
      const error = /^(.+?\.asc):(\d+): error: (.+)$/i.exec(line)
      if (line.startsWith('AMOS: no errors') || error?.[3].endsWith('(AMOS)')) found.clear()     // AMOS shows one at a time
      if (!error) continue
      const file = path.resolve(state.folder, error[1]), at = Math.max(0, error[2] - 1)
      found.set(file, [...found.get(file) || [], Object.assign(new vscode.Diagnostic(new vscode.Range(at, 0, at, 1000), error[3]), { source: 'AMOS' })])
    }
    problems.clear()
    for (const [file, list] of found) problems.set(vscode.Uri.file(file), list)
  }
}

// --- Tabs

const dark = () => [vscode.ColorThemeKind.Dark, vscode.ColorThemeKind.HighContrast].includes(vscode.window.activeColorTheme.kind) ? 'dark' : 'light'

function frame(panel, url) {
  const origin = new URL(url).origin
  panel.webview.html = `<!DOCTYPE html><html><head><meta http-equiv="Content-Security-Policy"
    content="default-src 'none'; frame-src ${origin}; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
    <style>html, body, iframe { margin: 0; padding: 0; border: 0; width: 100%; height: 100%; overflow: hidden }</style></head>
    <body><iframe src="${url}" allow="autoplay; fullscreen"></iframe><script>
    const code = acquireVsCodeApi()
    addEventListener('message', e => {
      if (e.origin === ${JSON.stringify(origin)}) code.postMessage(e.data)
      else if (e.data?.saved) document.querySelector('iframe').contentWindow.postMessage(e.data, ${JSON.stringify(origin)})
    })</script></body></html>`
}

async function showPage() {
  await ask('state')
  if (page) { page.reveal(undefined, true); if (page.address === address) return }
  else {
    page = vscode.window.createWebviewPanel('amosWinuae.page', 'AMOS', vscode.ViewColumn.Beside, { enableScripts: true, retainContextWhenHidden: true })
    const shownIn = page
    page.webview.onDidReceiveMessage(async message => {
      if (typeof message?.results === 'string') showResults(message.results).catch(tell)
      if (typeof message?.save !== 'string') return
      let answer
      try { answer = { saved: await saveFor(message.save, message.test) } } catch (error) { answer = { saved: [], error: error.message } }
      shownIn.webview.postMessage(answer)
    })
    page.onDidDispose(() => { page = undefined; users-- })
    watch()
  }
  page.address = address
  frame(page, `${address}?theme=${dark()}`)
}

async function showResults(folder) {
  if (!/^[\w-]+$/.test(folder)) return
  await ask('state')
  if (!results) {
    results = vscode.window.createWebviewPanel('amosWinuae.results', 'AMOS report', vscode.ViewColumn.Active, { enableScripts: true })
    results.onDidDispose(() => { results = undefined })
  }
  frame(results, `${address}results/${folder}/results.html?theme=${dark()}`)
  results.reveal()
}

// --- The Testing view

function listTests(state) {
  if (!tests || state.problem) return
  for (const [id] of tests.items) if (!state.tests.some(test => test.name === id)) tests.items.delete(id)
  for (const { name, machine } of state.tests) {
    const item = tests.items.get(name) || tests.createTestItem(name, name)
    item.description = machine || state.machine
    tests.items.add(item)
  }
}

async function runTests(request, token) {
  const run = tests.createTestRun(request), left = new Set(request.exclude || []), wanted = []
  ;(request.include || tests.items).forEach(item => { if (!left.has(item)) wanted.push(item) })
  wanted.forEach(item => run.enqueued(item))
  try {
    for (const item of wanted) {
      if (token.isCancellationRequested) { run.skipped(item); continue }
      run.started(item)
      const from = Date.now()
      let stop
      try {
        const saved = await saveFor('test', item.id)
        const { number } = await ask('start', { name: 'test', test: item.id, saved })
        const cancel = () => ask('cancel', { place: 'main' }).catch(tell)
        stop = token.onCancellationRequested(cancel)
        if (token.isCancellationRequested) cancel()
        const { state, job } = await follow(number, line => run.appendOutput(line + '\r\n', undefined, item))
        const last = state.tests.find(test => test.name === item.id)?.last, took = Date.now() - from
        // A compile error makes no results: then the newest results are of an earlier run
        const ran = last && job.lines.some(line => line.includes(last.folder)) ? last : undefined
        if (job.stopped) run.skipped(item)
        else if (job.code) run.failed(item, new vscode.TestMessage(ran?.message || job.lines.filter(line => line.trim()).at(-1) || 'Failed'), took)
        else if (ran?.result === 'look') run.errored(item, new vscode.TestMessage(`Finished, but look at this: ${ran.message}`), took)
        else run.passed(item, took)
        if (ran?.page && !job.stopped && wanted.length === 1 && state.show_results) await showResults(ran.folder)
      } catch (error) { run.errored(item, new vscode.TestMessage(error.message)) } finally { stop?.dispose() }
    }
  } finally { run.end() }
}

// --- F5: play. This is no debugger: it only starts, waits and stops.

class Player {
  constructor(config) {
    this.config = config
    this.sender = new vscode.EventEmitter()
    this.onDidSendMessage = this.sender.event
    this.number = 1
  }
  send(type, more) { this.sender.fire({ seq: this.number++, type, ...more }) }
  say(text) { this.send('event', { event: 'output', body: { category: 'stdout', output: text + '\n' } }) }
  handleMessage(message) {
    if (message.type !== 'request') return
    const answer = (body, error) => this.send('response', { request_seq: message.seq, command: message.command, success: !error, body, message: error })
    if (message.command === 'initialize') { answer({ supportsConfigurationDoneRequest: true, supportsTerminateRequest: true }); this.send('event', { event: 'initialized' }) }
    else if (message.command === 'launch') { answer(); this.play().catch(error => this.fail(error)) }
    else if (message.command === 'terminate') { answer(); this.finish().catch(tell).finally(() => this.end()) }   // Stop: first the log files
    else if (message.command === 'disconnect') { this.finish().catch(tell).finally(() => { answer(); this.end() }) }
    else if (message.command === 'threads') answer({ threads: [] })
    else answer({})
  }
  async play() {
    const saved = await saveFor('play')
    await this.quiet()
    const { number } = await ask('start', { name: 'play', machine: this.config.machine, record: !!this.config.record, saved })
    this.started = true
    const { job } = await follow(number, line => this.say(line))
    if (this.finishing) return
    if (job.code) { this.started = false; throw new Error(job.lines.filter(line => line.trim()).at(-1) || 'The program did not start') }
    this.say('Your program runs. Press Stop, or close WinUAE, to see the report.')
    while (!this.finishing) {                      // closed by hand: the control page then collects the results
      const state = await ask('state')
      if (!state.playing && !this.finishing) { this.started = false; await this.collected(); return this.end() }
      await sleep(1000)
    }
  }
  async quiet() {                                  // after Restart the last Stop can still be busy
    for (let i = 0; i < 60; i++) {
      const job = (await ask('state')).jobs.main
      if (!job || job.code !== null || job.title !== 'Stop') return
      await sleep(500)
    }
  }
  finish() { return this.finishing ??= this.stop() }
  async stop() {
    if (!this.started) return
    const state = await ask('state')
    if (state.jobs.main?.code === null && state.jobs.main.title === 'Run') { return ask('cancel', { place: 'main' }) }
    if (state.playing?.alive) await ask('start', { name: 'stop' })
    await this.collected()
  }
  async collected() {
    const { jobs } = await ask('state')
    if (jobs.main?.title !== 'Stop') return
    const { state, job } = await follow(jobs.main.number, line => this.say(line))
    const last = state.runs.find(run => job.lines.some(line => line.includes(run.folder)))
    if (last?.page && state.show_results) await showResults(last.folder)
  }
  fail(error) { this.say(error.message); tell(error); this.end() }
  end() { if (!this.ended) { this.ended = true; this.send('event', { event: 'terminated' }) } }
  dispose() { this.sender.dispose() }
}

module.exports = { activate, deactivate() { users = 0 } }
