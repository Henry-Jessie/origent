// Request provenance only: never change prompts, sampling, or model responses.
export default async function ({ client }) {
  const context = new Map();
  return {
    "experimental.chat.messages.transform": async (_input, output) => {
      if (!output.messages.length) return;
      const sessionID = output.messages[0].info.sessionID;
      context.set(sessionID, output.messages
        .filter(({ info }) => info.role === "assistant" &&
          info.agent === "compaction" && info.summary && !info.error)
        .map(({ info }) => info.id));
    },
    "chat.headers": async (input, output) => {
      const provenance = {
        agent: input.agent,
        context_summary_ids: input.agent === "build" ? (context.get(input.sessionID) ?? []) : [],
      };
      if (input.agent === "compaction") {
        const result = await client.session.messages({
          path: { id: input.sessionID }, query: { limit: 1 }, throwOnError: true,
        });
        const info = result.data[0]?.info;
        if (!info || info.role !== "assistant" || info.agent !== "compaction" ||
            !info.summary || info.parentID !== input.message.id || info.finish) {
          throw new Error("Cannot identify the pending OpenCode compaction message");
        }
        provenance.message_id = info.id;
      }
      output.headers["x-hwe-opencode"] = JSON.stringify(provenance);
    },
  };
}
