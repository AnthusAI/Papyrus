/** Prints, as JSON, the newsletter function's environment, its bundled environment file and their sizes for the config on argv[2] (features_backend/platform/lambda-environment-budget.feature). */
import { bundledEnvironmentFile } from "../amplify/functions/shared/bundled-environment";
import { environmentSize } from "../amplify/lambda-environment-budget";
import { newsletterBundledEnvironment, newsletterEnvironment } from "../amplify/plugins/newsletter/papyrus.plugin";

const config = JSON.parse(process.argv[2]);
const environment = newsletterEnvironment(config, "table", "/key");
const bundled = newsletterBundledEnvironment(config);
const file = bundledEnvironmentFile(bundled);
console.log(JSON.stringify({
  environment,
  environmentBytes: environmentSize(environment).total,
  asVariablesBytes: environmentSize({ ...environment, ...bundled }).total,
  file: file && "content" in file ? { name: file.to, variables: JSON.parse(file.content) } : undefined,
}));
