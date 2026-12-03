// Trilha de efeitos sintetizada a partir dos eventos de cada cartão (saida/eventos.json).
// Nada de amostra de áudio de terceiros: cada som é gerado aqui, com semente fixa (sai igual toda vez).
// Uso: node render/som.mjs saida/eventos.json saida/som.wav
import fs from 'node:fs';

const [arqEventos, arqSaida] = process.argv.slice(2);
if (!arqEventos || !arqSaida) { console.error('uso: node render/som.mjs <eventos.json> <saida.wav>'); process.exit(2); }
const cartoes = Object.values(JSON.parse(fs.readFileSync(arqEventos, 'utf8'))).sort((a, b) => a.inicio - b.inicio);

const TAXA = 44100;
const duracao = Math.ceil(Math.max(...cartoes.map(c => c.inicio + c.dur)) + 0.6);
const canal = [new Float32Array(TAXA * duracao), new Float32Array(TAXA * duracao)];

let s = 7919;
const acaso = () => ((s = (s * 48271) % 2147483647) / 2147483647);

// escreve uma amostra com posição no estéreo (-1 esquerda, 1 direita)
function pinta(i, v, lado = 0) {
  if (i < 0 || i >= canal[0].length) return;
  canal[0][i] += v * Math.min(1, 1 - lado);
  canal[1][i] += v * Math.min(1, 1 + lado);
}
const amostra = t => Math.round(t * TAXA);

// sino suave: duas senoides levemente desafinadas com decaimento exponencial
function sino(t, freq, vol = 0.18, queda = 0.5, lado = 0) {
  const n = amostra(queda * 5), i0 = amostra(t);
  for (let k = 0; k < n; k++) {
    const x = k / TAXA, env = Math.min(1, x / 0.006) * Math.exp(-x / queda);
    pinta(i0 + k, (Math.sin(6.2832 * freq * x) + 0.4 * Math.sin(6.2832 * freq * 2.005 * x) * Math.exp(-x / (queda * 0.3))) * env * vol, lado);
  }
}
// clique curto: ruído com envelope bem rápido passando por um filtro de um polo
function clique(t, brilho = 0.5, vol = 0.05, lado = 0) {
  const n = amostra(0.012), i0 = amostra(t); let y = 0;
  for (let k = 0; k < n; k++) { y += brilho * ((acaso() * 2 - 1) - y); pinta(i0 + k, y * vol * (1 - k / n), lado); }
}
// sopro: ruído que abre ou fecha o filtro ao longo do gesto (troca de cartão, papel)
function sopro(t, dur, vol = 0.12, abre = true, lado = 0) {
  const n = amostra(dur), i0 = amostra(t); let y = 0;
  for (let k = 0; k < n; k++) {
    const p = k / n, c = abre ? 0.02 + 0.3 * p : 0.32 - 0.3 * p;
    y += c * ((acaso() * 2 - 1) - y);
    pinta(i0 + k, y * vol * Math.sin(Math.PI * p) * 2, lado * (abre ? p * 2 - 1 : 1 - p * 2));
  }
}
// batida: senoide grave que despenca de tom, para carimbo e revelação
function batida(t, vol = 0.4) {
  const n = amostra(0.4), i0 = amostra(t); let fase = 0;
  for (let k = 0; k < n; k++) {
    const x = k / TAXA, f = 55 + 110 * Math.exp(-x / 0.04);
    fase += 6.2832 * f / TAXA;
    pinta(i0 + k, Math.sin(fase) * Math.exp(-x / 0.11) * vol);
  }
}
// subida: tom que desliza, para o relógio e os raios
function subida(t, dur, f0, f1, vol = 0.04) {
  const n = amostra(dur), i0 = amostra(t); let fase = 0;
  for (let k = 0; k < n; k++) {
    const p = k / n; fase += 6.2832 * (f0 + (f1 - f0) * p * p) / TAXA;
    pinta(i0 + k, Math.sin(fase) * Math.sin(Math.PI * p) * vol);
  }
}
// contador: cliques que vão rareando, e um sino quando o número assenta
function contador(t, dur, freq, lado) {
  const passos = Math.max(10, Math.round(dur * 18));
  for (let k = 0; k < passos; k++) clique(t + dur * Math.sqrt(k / passos), 0.3 + 0.6 * k / passos, 0.04, lado + (acaso() - 0.5) * 0.4);
  sino(t + dur, freq, 0.2, 0.35, lado); sino(t + dur, freq / 2, 0.08, 0.3, lado);
}

// escala maior de lá, que sobe de cartão em cartão
const ESCALA = [220, 246.94, 277.18, 329.63, 369.99, 440, 493.88, 554.37, 659.25, 739.99, 880];
const nota = n => ESCALA[Math.max(0, Math.min(ESCALA.length - 1, n))];

cartoes.forEach((c, n) => {
  const T = c.inicio, f = nota(n % ESCALA.length), lado = n % 2 ? 0.25 : -0.25;
  if (n) sopro(T - 0.35, 0.65, 0.1, n % 2 === 0, lado);
  let passo = 0;
  for (const e of c.eventos) {
    const t = T + e.t, d = e.dur || 1;
    switch (e.tipo) {
      case 'conta': contador(t, d, f * 2, lado); break;
      case 'revela': case 'pico': sino(t, f * 2, 0.16, 0.5, -lado); batida(t, 0.18); break;
      case 'faisca': sino(t, f * 3, 0.08, 0.6); clique(t, 0.9, 0.06); break;
      case 'numero': case 'titulo': case 'frase': [0, 0.11, 0.22].forEach((x, i) => sino(t + x, [220, 277.18, 329.63][i], 0.14, 0.4, -0.3 + i * 0.3)); break;
      case 'carimbo': batida(t + 0.4, 0.5); clique(t + 0.4, 0.8, 0.12); break;
      case 'carta': case 'folha': case 'poster': case 'balao': sopro(t, 0.55, 0.1, true, lado); break;
      case 'vira': case 'destaca': sopro(t, d, 0.1, false, -lado); sino(t + d, f, 0.14, 0.45); break;
      case 'raios': subida(t, d, 180, 540, 0.035); break;
      case 'janelas': for (let k = 0; k < 20; k++) sino(t + k * d / 20, 660 + (k % 5) * 110, 0.025, 0.06, k % 2 ? 0.35 : -0.35); break;
      case 'pontos': case 'linhas': case 'imprime': { const k = Math.round(d * 16); for (let i = 0; i < k; i++) clique(t + i * d / k, 0.5 + 0.4 * i / k, 0.03, (acaso() - 0.5) * 0.7); break; }
      case 'capa': case 'linha': clique(t, 0.7, 0.05); sino(t, nota(4 + (passo++ % 6)) * 2, 0.04, 0.12); break;
      case 'sequencia': case 'conta-fim': case 'numeros': sino(t, f * 1.5, 0.12, 0.45, lado); break;
      case 'fim': case 'arroba': [5, 7, 8, 10].forEach((g, i) => sino(t + i * 0.08, nota(g), 0.16, 0.8, -0.4 + i * 0.27)); sino(t, 110, 0.18, 1); break;
    }
  }
});

// limita com tanh e normaliza o pico em -3 dB
let pico = 0;
for (const ch of canal) for (let i = 0; i < ch.length; i++) { ch[i] = Math.tanh(ch[i] * 1.3); pico = Math.max(pico, Math.abs(ch[i])); }
const ganho = pico ? 0.708 / pico : 1, n = canal[0].length;
const wav = Buffer.alloc(44 + n * 4);
wav.write('RIFF', 0); wav.writeUInt32LE(36 + n * 4, 4); wav.write('WAVE', 8); wav.write('fmt ', 12);
wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(2, 22); wav.writeUInt32LE(TAXA, 24);
wav.writeUInt32LE(TAXA * 4, 28); wav.writeUInt16LE(4, 32); wav.writeUInt16LE(16, 34); wav.write('data', 36); wav.writeUInt32LE(n * 4, 40);
for (let i = 0; i < n; i++) {
  wav.writeInt16LE(Math.round(Math.max(-1, Math.min(1, canal[0][i] * ganho)) * 32767), 44 + i * 4);
  wav.writeInt16LE(Math.round(Math.max(-1, Math.min(1, canal[1][i] * ganho)) * 32767), 46 + i * 4);
}
fs.writeFileSync(arqSaida, wav);
console.log(`som: ${arqSaida} · ${duracao} s`);
