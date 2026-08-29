import { readFile } from "node:fs/promises"

const packageJson = JSON.parse(await readFile(new URL("../package.json", import.meta.url), "utf8"))
const packageLock = JSON.parse(await readFile(new URL("../package-lock.json", import.meta.url), "utf8"))
const expectedVersion = packageJson.version
const lockfileVersions = [packageLock.version, packageLock.packages?.[""].version]

if (!expectedVersion || lockfileVersions.some((version) => version !== expectedVersion)) {
  console.error("Version metadata is inconsistent.")
  console.error(`package.json: ${expectedVersion || "missing"}`)
  console.error(`package-lock.json: ${lockfileVersions.join(", ")}`)
  process.exitCode = 1
} else {
  console.log(`Version metadata is consistent: ${expectedVersion}`)
}
