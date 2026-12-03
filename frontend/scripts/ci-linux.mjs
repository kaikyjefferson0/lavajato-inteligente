/**
 * Roda a mesma sequência do job "Frontend (lint, typecheck, testes, build)" do CI num container Linux.
 *
 * Uso (dentro de frontend/, no cmd, PowerShell ou bash; precisa do Docker Desktop aberto):
 *
 *   npm run ci:linux
 *
 * - A versão do Node vem do `node-version` de .github/workflows/ci.yml, então as duas nunca se separam.
 *   `--pull=always` baixa a versão mais nova dessa linha, como o GitHub Actions faz.
 * - O caminho da pasta é o diretório atual (process.cwd()), em formato do Windows ou de Unix; não
 *   depende de %cd% (só cmd) nem de $(pwd) (só bash).
 * - node_modules e dist ficam em volumes anônimos do container: o `npm ci` do Linux não apaga o
 *   node_modules do Windows nem deixa binários de Linux nele, e o build não mexe no dist local.
 * - Volumes descartados no fim (--rm). Se algo falhar, o script termina com o mesmo código de saída.
 */
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const workflow = readFileSync(fileURLToPath(new URL('../../.github/workflows/ci.yml', import.meta.url)), 'utf8')
const versao = workflow.match(/node-version:\s*['"]?([\w.]+)/)?.[1]
if (!versao) {
  console.error('ci:linux: não achei "node-version" em .github/workflows/ci.yml')
  process.exit(1)
}

const pasta = process.cwd()
const sequencia = 'npm ci && npm run lint && npm run typecheck && npm test -- --run && npm run build'
const argumentos = [
  'run',
  '--rm',
  '--pull=always',
  '-v',
  `${pasta}:/app`,
  '-v',
  '/app/node_modules',
  '-v',
  '/app/dist',
  '-w',
  '/app',
  `node:${versao}`,
  'sh',
  '-c',
  `node --version && ${sequencia}`,
]

console.log(`ci:linux: node:${versao} em ${pasta}`)
const resultado = spawnSync('docker', argumentos, { stdio: 'inherit' })
if (resultado.error) {
  console.error(`ci:linux: não consegui rodar o Docker (${resultado.error.message}). O Docker Desktop está aberto?`)
  process.exit(1)
}
process.exit(resultado.status ?? 1)
