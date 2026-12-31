// Presentation only: network reads and backend generation never wait on this buffer.
export const CHARACTERS_PER_SECOND = 35;
const CHARACTERS_PER_TICK = 2;
const TICK_MS = Math.round(1000 * CHARACTERS_PER_TICK / CHARACTERS_PER_SECOND);
const PARAGRAPH_PAUSE_MS = 150;

export function createPacedStream(
  onUpdate: (text: string) => void,
  { reducedMotion = false } = {},
) {
  let target = "";
  let visible = "";
  let timer: ReturnType<typeof setTimeout> | undefined;
  let finished = false;
  let cancelled = false;
  let resolveDone: () => void;
  const done = new Promise<void>((resolve) => { resolveDone = resolve; });

  function clearTimer() {
    if (timer !== undefined) clearTimeout(timer);
    timer = undefined;
  }

  function publish(text: string) {
    if (visible !== text) {
      visible = text;
      onUpdate(text);
    }
  }

  function schedule(delay = TICK_MS) {
    if (cancelled || timer !== undefined) return;
    if (visible === target) {
      if (finished) resolveDone();
      return;
    }
    if (reducedMotion) {
      publish(target);
      if (finished) resolveDone();
      return;
    }
    timer = setTimeout(() => {
      timer = undefined;
      if (cancelled) return;
      // Iterate Unicode code points rather than splitting surrogate pairs.
      let next = visible;
      let paragraphBreak = false;
      for (const character of Array.from(target.slice(visible.length)).slice(0, CHARACTERS_PER_TICK)) {
        next += character;
        if (next.endsWith("\n\n")) {
          paragraphBreak = true;
          break;
        }
      }
      publish(next);
      schedule(TICK_MS + (paragraphBreak ? PARAGRAPH_PAUSE_MS : 0));
    }, delay);
  }

  return {
    append(text: string) {
      if (cancelled || finished) return;
      target += text;
      schedule();
    },
    reset() {
      if (cancelled || finished) return;
      clearTimer();
      target = "";
      publish("");
    },
    finish(text: string): Promise<void> {
      if (cancelled || finished) return done;
      finished = true;
      target = text;
      // Final server output is authoritative (e.g. citation validation).
      // Preserve only the matching prefix; never display a stale suffix.
      if (!target.startsWith(visible)) {
        clearTimer();
        const finalCharacters = Array.from(target);
        let prefix = "";
        let i = 0;
        for (const character of visible) {
          if (character !== finalCharacters[i++]) break;
          prefix += character;
        }
        publish(prefix);
      }
      schedule();
      return done;
    },
    cancel() {
      cancelled = true;
      clearTimer();
      resolveDone();
    },
  };
}
