export type StreamEvent<T> =
  | { type: "status" | "reset" }
  | { type: "delta"; text: string }
  | { type: "final"; data: T }
  | { type: "error"; message: string };

/** Read arbitrary network chunks (including split UTF-8 and JSON boundaries). */
export async function readChatStream<T>(
  response: Response,
  onEvent: (event: StreamEvent<T>) => void,
): Promise<T> {
  if (!response.body) throw new Error("The response stream is unavailable.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      if (done && buffer.trim()) lines.push(buffer);
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line) as StreamEvent<T>;
        if (event.type === "error") throw new Error(event.message);
        if (event.type === "final") return event.data;
        if (event.type === "delta" || event.type === "reset" || event.type === "status") {
          onEvent(event);
        }
      }
      if (done) throw new Error("The response was interrupted. Please try again.");
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
