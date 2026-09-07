import { ArrowUpRight, ShieldCheck } from 'lucide-react';

export function Navbar() {
  const scrollToStart = () => {
    document.getElementById('get-started')?.scrollIntoView({ behavior: 'smooth' });
  };

  return (
    <header className="relative z-20 border-b border-[hsl(var(--border)/.72)]">
      <div className="mx-auto flex h-[76px] max-w-[1240px] items-center justify-between px-5 sm:px-8 lg:px-10">
        <a href="#top" className="flex items-center gap-3" data-testid="link-brand">
          <span className="grid size-9 place-items-center rounded-[10px] bg-[hsl(var(--primary))] text-[hsl(var(--accent))] shadow-[0_7px_14px_hsl(184_44%_14%/.14)]">
            <ShieldCheck size={18} strokeWidth={2.2} />
          </span>
          <span className="font-display text-[17px] font-bold tracking-[0.16em] text-[hsl(var(--primary))]">PRAMAAN</span>
        </a>
        <nav className="hidden items-center gap-8 md:flex" aria-label="Main navigation">
          <a href="#how-it-works" className="text-[13px] font-semibold text-[hsl(var(--muted-foreground))] transition-colors hover:text-[hsl(var(--primary))]" data-testid="link-approach">Approach</a>
          <a href="#get-started" className="text-[13px] font-semibold text-[hsl(var(--muted-foreground))] transition-colors hover:text-[hsl(var(--primary))]" data-testid="link-get-started">Get started</a>
        </nav>
        <button type="button" onClick={scrollToStart} className="group flex items-center gap-2 rounded-full border border-[hsl(var(--primary)/.18)] bg-[hsl(var(--card)/.5)] px-4 py-2 text-[12px] font-bold text-[hsl(var(--primary))] transition-all hover:border-[hsl(var(--primary)/.45)] hover:bg-[hsl(var(--card))]" data-testid="button-navbar-get-started">
          Add a device
          <ArrowUpRight size={14} className="transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
        </button>
      </div>
    </header>
  );
}