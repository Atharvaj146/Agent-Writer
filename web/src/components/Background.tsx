/** Slow-moving aurora + grid: the ambient backdrop of the whole app. */
export default function Background() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="absolute -top-1/3 -left-1/4 h-[70vmax] w-[70vmax] rounded-full bg-iris-600/25 blur-[120px] animate-aurora" />
      <div
        className="absolute -right-1/4 top-1/4 h-[55vmax] w-[55vmax] rounded-full bg-ember-400/12 blur-[140px] animate-aurora"
        style={{ animationDelay: "-8s" }}
      />
      <div
        className="absolute -bottom-1/3 left-1/4 h-[50vmax] w-[50vmax] rounded-full bg-fuchsia-500/10 blur-[130px] animate-aurora"
        style={{ animationDelay: "-15s" }}
      />
      <div
        className="absolute inset-0 opacity-[0.07]"
        style={{
          backgroundImage:
            "linear-gradient(rgba(255,255,255,.5) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,.5) 1px, transparent 1px)",
          backgroundSize: "64px 64px",
          maskImage: "radial-gradient(ellipse at 50% 20%, black 20%, transparent 70%)",
        }}
      />
      <div className="absolute inset-0 bg-gradient-to-b from-transparent via-ink-950/40 to-ink-950" />
    </div>
  );
}
