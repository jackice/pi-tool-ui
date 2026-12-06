const FRAMES = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏'] as const;
const ASCII_FRAMES = ['|', '/', '-', '\\'] as const;
const INTERVAL_MS = 120;
type Animate = (glyph: string, ascii: string) => boolean;

export class BashAnimation {
  private readonly running = new Set<string>();
  private readonly cards = new Map<string, Animate>();
  private timer: ReturnType<typeof setInterval> | undefined;
  private origin = 0;

  start(id: string): void {
    if (this.running.size === 0) this.origin = performance.now();
    this.running.add(id);
  }

  end(id: string): void {
    this.running.delete(id);
    this.detach(id);
  }

  detach(id: string): void {
    this.cards.delete(id);
    if (this.cards.size === 0) this.stopTimer();
  }

  clear(): void {
    this.running.clear();
    this.cards.clear();
    this.stopTimer();
  }

  current(id: string): readonly [string, string] | undefined {
    return this.running.has(id) && this.timer !== undefined ? this.frame() : undefined;
  }

  private frame(): readonly [string, string] {
    const step = Math.floor((performance.now() - this.origin) / INTERVAL_MS);
    return [FRAMES[step % FRAMES.length]!, ASCII_FRAMES[step % ASCII_FRAMES.length]!];
  }

  attach(id: string, card: Animate): void {
    if (!this.running.has(id)) return;
    this.cards.set(id, card);
    if (this.timer !== undefined) return;
    const bashAnimationTick = () => {
      const [glyph, ascii] = this.frame();
      for (const [key, draw] of this.cards) {
        let keep = false;
        try { keep = draw(glyph, ascii); } catch { /* 单张卡片失败不能阻断其他卡片。 */ }
        if (!keep && this.cards.get(key) === draw) this.detach(key);
      }
    };
    this.timer = setInterval(bashAnimationTick, INTERVAL_MS);
    this.timer.unref();
  }

  private stopTimer(): void {
    clearInterval(this.timer);
    this.timer = undefined;
  }
}
