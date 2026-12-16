/**
 * Prints the resource count of every CloudFormation template for one backend configuration, as JSON.
 *
 *   npx tsx scripts/report-backend-stack-sizes.ts '<backend json>'
 */
import { CLOUDFORMATION_STACK_LIMIT, measureBackendStacks } from "./backend-stack-sizes";

async function main() {
const backend = process.argv[2] ? JSON.parse(process.argv[2]) : {};
const sizes = await measureBackendStacks(backend, backend.brandId);
const total = sizes.reduce((sum, size) => sum + size.resources, 0);
console.log(JSON.stringify({ total, limit: CLOUDFORMATION_STACK_LIMIT, stacks: sizes.map((size) => ({ ...size, headroom: CLOUDFORMATION_STACK_LIMIT - size.resources })) }, null, 1));
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
