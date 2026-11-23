// OpenCode 1.18.22 session/compaction.ts serialize + core buildPrompt.
// Keep JavaScript's JSON serialization and UTF-16 truncation behavior.
import fs from "node:fs";
import assert from "node:assert/strict";

const assets = JSON.parse(fs.readFileSync(new URL("./assets/opencode-1.18.22-compaction.json", import.meta.url)));
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const { messages, summary, trigger } = input;
const asOf = summary.time.created;
const TOOL_OUTPUT_MAX_CHARS = 2000;
const truncate = (value) => value.length <= TOOL_OUTPUT_MAX_CHARS
  ? value : `${value.slice(0, TOOL_OUTPUT_MAX_CHARS)}\n[truncated]`;

let restoredToolResults = 0;
const serialize = (message) => {
  if (message.info.role === "user") {
    const text = message.parts.filter((part) => part.type === "text" && !part.ignored)
      .map((part) => part.text).filter(Boolean).join("\n");
    const files = message.parts.flatMap((part) => part.type === "file"
      ? [`[Attached ${part.mime}: ${part.filename ?? "file"}]`] : []);
    return [...(text ? [`[User]: ${text}`] : []), ...files].join("\n");
  }
  return message.parts.flatMap((part) => {
    if (part.type === "text") return part.text ? [`[Assistant]: ${part.text}`] : [];
    if (part.type === "reasoning") return part.text ? [`[Assistant reasoning]: ${part.text}`] : [];
    if (part.type !== "tool") return [];
    const call = `[Assistant tool call]: ${part.tool}(${JSON.stringify(part.state.input)})`;
    if (part.state.status === "completed") {
      const attachments = (part.state.attachments ?? []).map(
        (item) => `[Attached ${item.mime}: ${item.filename ?? "file"}]`);
      const compacted = part.state.time.compacted;
      if (compacted && compacted > asOf) restoredToolResults++;
      const output = compacted && compacted <= asOf
        ? "[Old tool result content cleared]"
        : truncate([part.state.output, ...attachments].join("\n"));
      return [call, `[Tool result]: ${output}`];
    }
    if (part.state.status === "error") return [call, `[Tool error]: ${part.state.error}`];
    return [call];
  }).join("\n");
};

const parentIndex = messages.findIndex((m) => m.info.id === summary.parentID);
assert(parentIndex >= 0, "Missing compaction trigger");
let history = messages.slice(0, parentIndex + 1);
if (trigger.overflow) {
  const replayIndex = history.findLastIndex((m) => m.info.role === "user"
    && !m.parts.some((p) => p.type === "compaction"));
  const earlier = history.slice(0, replayIndex);
  if (replayIndex >= 0 && earlier.some((m) => m.info.role === "user"
      && !m.parts.some((p) => p.type === "compaction"))) history = earlier;
}
if (history.at(-1)?.info.id === summary.parentID) history = history.slice(0, -1);
assert(!history.some((m) => m.info.agent === "compaction"), "HWE source must have at most one compaction");
if (trigger.tail_start_id) {
  const tailIndex = history.findIndex((m) => m.info.id === trigger.tail_start_id);
  assert(tailIndex > 0, "Invalid preserved-tail boundary");
  history = history.slice(0, tailIndex);
}
const conversation = history.map(serialize).filter(Boolean).join("\n\n");
const prompt = [
  `Here is the conversation so far:\n\n<conversation>\n${conversation}\n</conversation>`,
  "Create a new anchored summary from the conversation history in the <conversation> tags above so another coding agent can continue the work.",
  assets.summary_template,
].join("\n\n");
const parent = messages[parentIndex].info;
const system = [assets.system, parent.system].filter(Boolean).join("\n");
process.stdout.write(JSON.stringify({ system, prompt, history_ids: history.map((m) => m.info.id),
  restored_tool_results: restoredToolResults }));
