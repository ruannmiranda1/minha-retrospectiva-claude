// Grava saida/retrospectiva.html como vídeo 1080×1920 a 30 quadros, com a trilha de efeitos.
//   node render/gravar.mjs            vídeo completo: saida/minha-retrospectiva.mp4 (+ versão leve, até ~25 MB)
//   node render/gravar.mjs --telas    só um quadro de cada cartão: saida/telas.jpg (para conferir antes)
//   node render/gravar.mjs --telas --pagina   as telas da página interativa (com o jogo e o "mais uma coisa")
//   node render/gravar.mjs --sem-som  vídeo sem a trilha
//   --saida <pasta>                    outra pasta de saída (padrão: ./saida ou RETRO_SAIDA)
// Precisa de Node 20+, FFmpeg e `npm install`. O navegador headless é baixado na primeira vez,
// a não ser que CHROME_PATH aponte para um Chrome ou Chromium já instalado.
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import puppeteer from 'puppeteer-core';
import { install, computeExecutablePath, Browser, detectBrowserPlatform, resolveBuildId } from '@puppeteer/browsers';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const argv = process.argv.slice(2);
const iSaida = argv.indexOf('--saida');
const SAIDA = path.resolve(iSaida >= 0 ? argv[iSaida + 1].replace(/^~/, os.homedir()) : process.env.RETRO_SAIDA || path.join(RAIZ, 'saida'));
const PAGINA = path.join(SAIDA, 'retrospectiva.html');
const args = new Set(argv);
const FPS = 30;

if (!fs.existsSync(PAGINA)) { console.error('falta saida/retrospectiva.html: rode antes `python3 retrospectiva.py montar`'); process.exit(2); }
if (spawnSync('ffmpeg', ['-version']).status !== 0) { console.error('falta o FFmpeg (macOS: brew install ffmpeg · Windows: winget install Gyan.FFmpeg)'); process.exit(2); }

async function navegador() {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH;
  const cacheDir = path.join(os.homedir(), '.cache', 'minha-retrospectiva');
  const platform = detectBrowserPlatform();
  const buildId = await resolveBuildId(Browser.CHROMEHEADLESSSHELL, platform, 'stable');
  const exe = computeExecutablePath({ browser: Browser.CHROMEHEADLESSSHELL, buildId, cacheDir, platform });
  if (!fs.existsSync(exe)) {
    console.error(`baixando o navegador headless (${buildId}), só na primeira vez...`);
    await install({ browser: Browser.CHROMEHEADLESSSHELL, buildId, cacheDir, platform });
  }
  return exe;
}

const ffmpeg = (a) => { const r = spawnSync('ffmpeg', ['-y', '-loglevel', 'error', ...a], { stdio: 'inherit' }); if (r.status) process.exit(r.status); };

const b = await puppeteer.launch({ executablePath: await navegador(), headless: true, args: ['--ignore-gpu-blocklist', '--enable-gpu', '--allow-file-access-from-files'] });
const p = await b.newPage();
await p.setViewport({ width: 1080, height: 1920, deviceScaleFactor: 1 });
await p.goto('file://' + PAGINA + (args.has('--pagina') ? '?capture' : '?capture&modo=video'), { waitUntil: 'load' });
await p.evaluate(() => window.__ready);
const { total, cartoes, gl } = await p.evaluate(() => ({ total: window.__total, cartoes: window.__cards, gl: window.__gl }));
if (!gl) console.error('aviso: sem WebGL neste navegador, o fundo sai liso');
const seek = (t) => p.evaluate((T) => window.__seek(T), t);

if (args.has('--telas')) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'telas-'));
  for (const [i, [, ini, dur]] of cartoes.entries()) {
    await seek(ini + dur - 0.5);
    await p.screenshot({ path: path.join(dir, `t${String(i).padStart(2, '0')}.png`) });
  }
  await b.close();
  const cols = 5, linhas = Math.ceil(cartoes.length / cols);
  ffmpeg(['-pattern_type', 'glob', '-i', path.join(dir, 't*.png'), '-vf', `scale=360:640,tile=${cols}x${linhas}:padding=8:color=0x222222`, '-frames:v', '1', path.join(SAIDA, 'telas.jpg')]);
  fs.rmSync(dir, { recursive: true, force: true });
  console.log(`telas: ${path.join(SAIDA, 'telas.jpg')} (${cartoes.length} cartões, ${total.toFixed(1)} s)`);
  process.exit(0);
}

fs.writeFileSync(path.join(SAIDA, 'eventos.json'), JSON.stringify(await p.evaluate(() => window.__eventos)));
const mudo = path.join(SAIDA, 'video-mudo.mp4');
const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-i', '-',
  '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', mudo], { stdio: ['pipe', 'inherit', 'inherit'] });
const n = Math.ceil(total * FPS);
for (let i = 0; i < n; i++) {
  await seek(i / FPS);
  const quadro = await p.screenshot({ type: 'jpeg', quality: 92 });
  if (!ff.stdin.write(quadro)) await new Promise((r) => ff.stdin.once('drain', r));
  if (i % (FPS * 10) === 0) console.error(`gravando ${Math.round((100 * i) / n)}%`);
}
ff.stdin.end();
await new Promise((r) => ff.on('close', r));
await b.close();

const final = path.join(SAIDA, 'minha-retrospectiva.mp4');
if (args.has('--sem-som')) fs.renameSync(mudo, final);
else {
  const wav = path.join(SAIDA, 'som.wav');
  const r = spawnSync(process.execPath, [path.join(RAIZ, 'render', 'som.mjs'), path.join(SAIDA, 'eventos.json'), wav], { stdio: 'inherit' });
  if (r.status) process.exit(r.status);
  ffmpeg(['-i', mudo, '-i', wav, '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', final]);
  fs.rmSync(mudo, { force: true });
}
ffmpeg(['-i', final, '-c:v', 'libx264', '-preset', 'slow', '-b:v', '1900k', '-maxrate', '2400k', '-bufsize', '4000k',
  '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', path.join(SAIDA, 'minha-retrospectiva-leve.mp4')]);
console.log(`vídeo: ${final} (${total.toFixed(1)} s) e a versão leve ao lado`);
