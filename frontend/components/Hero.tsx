import { ArrowDown, ArrowRight, CircleDot } from 'lucide-react';

export function Hero() {
  const scrollToFlowMap = () => {
    document.getElementById('pramaan-flow-map')?.scrollIntoView({ behavior: 'smooth' });
  };

  return (
    <section id="top" className="relative overflow-hidden">
      <div className="hero-grid pointer-events-none absolute inset-0 opacity-80" />
      <div className="relative mx-auto grid max-w-[1240px] gap-14 px-5 pb-20 pt-16 sm:px-8 sm:pt-24 lg:grid-cols-[1.04fr_.96fr] lg:gap-8 lg:px-10 lg:pb-28 lg:pt-28">
        <div className="max-w-[700px]">
          <div className="reveal eyebrow mb-7 flex items-center gap-3 text-[hsl(var(--primary)/.66)]">
            <span className="inline-block size-2 rounded-full bg-[hsl(var(--accent))] shadow-[0_0_0_5px_hsl(var(--accent)/.16)]" />
            The evidence layer for network security
          </div>
          <div className="reveal reveal-delay-1 mb-4 font-mono text-[12px] font-bold uppercase tracking-[.3em] text-[hsl(var(--accent-foreground))]">PRAMAAN</div>
          <h1 className="reveal reveal-delay-1 font-display text-[clamp(3.35rem,7.3vw,6.6rem)] font-bold leading-[.92] tracking-[-.07em] text-[hsl(var(--primary))]">
            See Every Risk.<br />
            <span className="text-[hsl(var(--muted-foreground)/.46)]">Prove Every</span><br />
            Control.
          </h1>
          <p className="reveal reveal-delay-2 mt-8 max-w-[500px] text-[16px] leading-7 text-[hsl(var(--muted-foreground))] sm:text-[18px]">
            AI-driven security compliance auditing for multi-vendor network infrastructure.
          </p>
          <div className="reveal reveal-delay-3 mt-9 flex flex-col items-start gap-5 sm:flex-row sm:items-center">
            <button type="button" onClick={scrollToFlowMap} className="group inline-flex items-center gap-3 rounded-full bg-[hsl(var(--primary))] px-6 py-3.5 text-[13px] font-bold text-[hsl(var(--primary-foreground))] shadow-[0_14px_25px_hsl(184_44%_14%/.15)] transition-all hover:-translate-y-0.5 hover:bg-[hsl(184_44%_20%)]" data-testid="button-hero-get-started">
              Get Started
              <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
            </button>
            <a href="#how-it-works" className="group inline-flex items-center gap-2 text-[13px] font-bold text-[hsl(var(--primary))]" data-testid="link-hero-approach">
              How Pramaan works
              <ArrowDown size={14} className="transition-transform group-hover:translate-y-1" />
            </a>
          </div>
        </div>

        <div className="reveal reveal-delay-2 flex items-start justify-center">
          <div className="w-full max-w-[490px] rounded-[20px] border border-[hsl(var(--primary)/.14)] bg-[hsl(var(--primary))] p-5 text-[hsl(var(--primary-foreground))] shadow-[0_30px_70px_hsl(184_44%_14%/.22)] sm:p-7">
            <div className="mb-5 flex items-start justify-between">
              <div>
                <div className="eyebrow text-[hsl(var(--primary-foreground)/.55)]">pramaan / workflow</div>
                <div className="mt-2 font-display text-xl font-bold">Network proof map</div>
              </div>
              <span className="pulse-mark grid size-9 place-items-center rounded-full bg-[hsl(var(--accent)/.18)] text-[hsl(var(--accent))]">
                <CircleDot size={17} />
              </span>
            </div>

            {/* Workflow diagram */}
            <div className="flex gap-3 mb-5">
              {/* REQUIRED column */}
              <div className="flex flex-col items-center gap-1 flex-1">
                <div className="w-full rounded-[8px] border border-[hsl(var(--primary-foreground)/.18)] bg-[hsl(var(--primary-foreground)/.07)] px-2 py-1.5 text-center">
                  <div className="font-mono text-[8px] uppercase tracking-widest text-[hsl(var(--accent)/.7)] mb-0.5">required</div>
                  <div className="font-display text-[11px] font-bold text-[hsl(var(--primary-foreground))]">External Device</div>
                </div>
                <div className="h-3 w-px bg-[hsl(var(--accent)/.35)]" />
                <div className="w-full rounded-[8px] border border-[hsl(var(--primary-foreground)/.18)] bg-[hsl(var(--primary-foreground)/.07)] px-2 py-1.5 text-center">
                  <div className="font-display text-[11px] font-bold text-[hsl(var(--primary-foreground))]">Security</div>
                  <div className="font-display text-[11px] font-bold text-[hsl(var(--accent))]">Dictionary</div>
                </div>
                <div className="h-3 w-px bg-[hsl(var(--accent)/.35)]" />
              </div>

              {/* Center arrow */}
              <div className="flex flex-col items-center justify-center pt-6">
                <div className="font-mono text-[8px] text-[hsl(var(--primary-foreground)/.4)] tracking-widest">maps</div>
                <div className="text-[hsl(var(--accent)/.7)] text-base leading-none">→</div>
              </div>

              {/* ACTUAL column */}
              <div className="flex flex-col items-center gap-1 flex-1">
                <div className="w-full rounded-[8px] border border-[hsl(var(--primary-foreground)/.18)] bg-[hsl(var(--primary-foreground)/.07)] px-2 py-1.5 text-center">
                  <div className="font-mono text-[8px] uppercase tracking-widest text-[hsl(var(--accent)/.7)] mb-0.5">actual</div>
                  <div className="font-display text-[11px] font-bold text-[hsl(var(--primary-foreground))]">App Host</div>
                </div>
                <div className="h-3 w-px bg-[hsl(var(--accent)/.35)]" />
                <div className="w-full rounded-[8px] border border-[hsl(var(--primary-foreground)/.18)] bg-[hsl(var(--primary-foreground)/.07)] px-2 py-1.5 text-center">
                  <div className="font-display text-[11px] font-bold text-[hsl(var(--primary-foreground))]">Evidence</div>
                </div>
                <div className="h-3 w-px bg-[hsl(var(--accent)/.35)]" />
              </div>
            </div>

            {/* Compliance box */}
            <div className="mb-5 w-full rounded-[10px] border border-[hsl(var(--accent)/.35)] bg-[hsl(var(--accent)/.1)] px-3 py-2.5 text-center">
              <div className="font-mono text-[8px] uppercase tracking-widest text-[hsl(var(--accent)/.7)] mb-1">compliance engine</div>
              <div className="flex items-center justify-center gap-2">
                <span className="font-mono text-[10px] font-bold text-emerald-400">PASS</span>
                <span className="text-[hsl(var(--primary-foreground)/.3)]">·</span>
                <span className="font-mono text-[10px] font-bold text-rose-400">CONTRADICTION</span>
                <span className="text-[hsl(var(--primary-foreground)/.3)]">·</span>
                <span className="font-mono text-[10px] font-bold text-amber-400">UNVERIFIED</span>
              </div>
            </div>

            {/* Footer row */}
            <div className="grid grid-cols-3 divide-x divide-[hsl(var(--primary-foreground)/.14)] border-t border-[hsl(var(--primary-foreground)/.14)] pt-4">
              <div><div className="font-display text-sm font-bold text-emerald-400">PASSED</div><div className="mt-1 font-mono text-[9px] uppercase tracking-wider text-[hsl(var(--primary-foreground)/.46)]">actual satisfies required</div></div>
              <div className="pl-4"><div className="font-display text-[11px] font-bold text-rose-400">CONTRADICTION</div><div className="mt-1 font-mono text-[9px] uppercase tracking-wider text-[hsl(var(--primary-foreground)/.46)]">value found, violates policy</div></div>
              <div className="pl-4"><div className="font-display text-sm font-bold text-amber-400">UNVERIFIED</div><div className="mt-1 font-mono text-[9px] uppercase tracking-wider text-[hsl(var(--primary-foreground)/.46)]">control not detected</div></div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}