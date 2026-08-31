import { ArrowDown, ArrowRight, Check, CircleDot, FileCheck2, Fingerprint, Network } from 'lucide-react';

export function Hero() {
  const scrollToStart = () => {
    document.getElementById('get-started')?.scrollIntoView({ behavior: 'smooth' });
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
            <button type="button" onClick={scrollToStart} className="group inline-flex items-center gap-3 rounded-full bg-[hsl(var(--primary))] px-6 py-3.5 text-[13px] font-bold text-[hsl(var(--primary-foreground))] shadow-[0_14px_25px_hsl(184_44%_14%/.15)] transition-all hover:-translate-y-0.5 hover:bg-[hsl(184_44%_20%)]" data-testid="button-hero-get-started">
              Get Started
              <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
            </button>
            <a href="#approach" className="group inline-flex items-center gap-2 text-[13px] font-bold text-[hsl(var(--primary))]" data-testid="link-hero-approach">
              How Pramaan works
              <ArrowDown size={14} className="transition-transform group-hover:translate-y-1" />
            </a>
          </div>
        </div>

        <div className="reveal reveal-delay-2 relative min-h-[370px] lg:min-h-[470px]">
          <div className="absolute right-0 top-4 w-full max-w-[490px] rounded-[20px] border border-[hsl(var(--primary)/.14)] bg-[hsl(var(--primary))] p-5 text-[hsl(var(--primary-foreground))] shadow-[0_30px_70px_hsl(184_44%_14%/.22)] sm:p-7">
            <div className="mb-12 flex items-start justify-between">
              <div>
                <div className="eyebrow text-[hsl(var(--primary-foreground)/.55)]">control posture / live</div>
                <div className="mt-2 font-display text-xl font-bold">Network proof map</div>
              </div>
              <span className="pulse-mark grid size-9 place-items-center rounded-full bg-[hsl(var(--accent)/.18)] text-[hsl(var(--accent))]">
                <CircleDot size={17} />
              </span>
            </div>
            <div className="relative mx-auto mb-8 h-[168px] max-w-[380px]">
              <div className="absolute left-[8%] top-[24%] h-px w-[34%] bg-[hsl(var(--accent)/.42)]" />
              <div className="absolute left-[53%] top-[28%] h-px w-[32%] bg-[hsl(var(--accent)/.42)]" />
              <div className="absolute left-[31%] top-[52%] h-px w-[39%] rotate-[28deg] bg-[hsl(var(--accent)/.42)]" />
              <div className="absolute left-[43%] top-[8%] h-[110px] w-px rotate-[29deg] bg-[hsl(var(--accent)/.35)]" />
              {[
                ['14%', '17%', 'R-042'],
                ['78%', '20%', 'F-018'],
                ['44%', '42%', 'J-109'],
                ['23%', '70%', 'R-077'],
                ['70%', '69%', 'F-052'],
              ].map(([left, top, label], index) => (
                <div key={label} className="absolute" style={{ left, top }}>
                  <div className={`grid size-8 place-items-center rounded-full border ${index === 2 ? 'border-[hsl(var(--accent))] bg-[hsl(var(--accent))] text-[hsl(var(--primary))]' : 'border-[hsl(var(--accent)/.5)] bg-[hsl(var(--primary))] text-[hsl(var(--accent))]'}`}>
                    {index === 2 ? <Fingerprint size={14} /> : <Network size={13} />}
                  </div>
                  <span className="absolute left-1/2 top-10 -translate-x-1/2 font-mono text-[9px] text-[hsl(var(--primary-foreground)/.48)]">{label}</span>
                </div>
              ))}
            </div>
            <div className="grid grid-cols-3 divide-x divide-[hsl(var(--primary-foreground)/.14)] border-t border-[hsl(var(--primary-foreground)/.14)] pt-4">
              <div><div className="font-display text-2xl font-bold">47</div><div className="mt-1 font-mono text-[9px] uppercase tracking-wider text-[hsl(var(--primary-foreground)/.46)]">controls mapped</div></div>
              <div className="pl-4"><div className="font-display text-2xl font-bold text-[hsl(var(--accent))]">0.8<span className="text-sm">s</span></div><div className="mt-1 font-mono text-[9px] uppercase tracking-wider text-[hsl(var(--primary-foreground)/.46)]">evidence latency</div></div>
              <div className="pl-4"><div className="font-display text-2xl font-bold">100<span className="text-sm">%</span></div><div className="mt-1 font-mono text-[9px] uppercase tracking-wider text-[hsl(var(--primary-foreground)/.46)]">traceable</div></div>
            </div>
          </div>
          <div className="absolute -bottom-1 left-0 hidden w-[235px] rounded-[15px] border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-4 shadow-[var(--shadow-md)] sm:block lg:left-[-25px]">
            <div className="flex items-center gap-2 text-[11px] font-bold text-[hsl(var(--primary))]"><FileCheck2 size={15} className="text-[hsl(var(--accent-foreground))]" /> evidence captured</div>
            <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-[hsl(var(--muted))]"><div className="h-full w-[78%] rounded-full bg-[hsl(var(--accent))]" /></div>
            <div className="mt-2 flex justify-between font-mono text-[9px] text-[hsl(var(--muted-foreground))]"><span>control set 08 / 11</span><span>78%</span></div>
          </div>
        </div>
      </div>
      <div className="mx-auto flex max-w-[1240px] items-center gap-4 px-5 pb-10 sm:px-8 lg:px-10">
        <div className="h-px flex-1 bg-[hsl(var(--border))]" />
        <span className="eyebrow text-[hsl(var(--muted-foreground)/.65)]">calm by design / rigorous by default</span>
        <div className="h-px flex-1 bg-[hsl(var(--border))]" />
      </div>
    </section>
  );
}