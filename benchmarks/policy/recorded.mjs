// ahmad-punch/contrib-scout, its AI policy part only. The whole command needs a GitHub token for its other
// checks. This calls the tool's own functions on the files its own list names, and prints what they return.
import { analyzePolicyFiles, POLICY_FILES } from "/work/src/src/checks/ai-policy.ts";
import { resolveRecordedPolicy } from "/work/src/src/checks/recorded-policy.ts";
import { loadPolicyDataset } from "/work/src/src/policy-dataset.ts";

const slug = process.argv[2];
const [owner, name] = slug.split("/");
const dataset = await loadPolicyDataset(fetch, null);
const files = [];
for (const path of POLICY_FILES) {
  const reply = await fetch(`https://raw.githubusercontent.com/${slug}/HEAD/${path}`);
  if (reply.ok) files.push({ path, text: await reply.text() });
  else if (reply.status !== 404) throw new Error(`${reply.status} for ${path}`);
}
const scan = analyzePolicyFiles(files);
const recorded = resolveRecordedPolicy(dataset, { owner, name }, scan);
process.stdout.write(JSON.stringify({ dataset: dataset.status, scan, recorded }));
