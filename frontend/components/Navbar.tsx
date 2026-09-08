import { ArrowRight, ShieldCheck } from 'lucide-react';

export function Navbar() {
  const scrollToStandardDevices = () => {
    document.getElementById('standard-devices')?.scrollIntoView({ behavior: 'smooth' });
  };

  return (
    <header className="relative z-20 sticky top-0 border-b border-[hsl(var(--border)/.72)] bg-[hsl(var(--background)/.85)] backdrop-blur-md">
      <div className="mx-auto flex h-[76px] max-w-[1240px] items-center justify-between px-5 sm:px-8 lg:px-10">
        <a href="#top" className="flex items-center gap-3" data-testid="link-brand">
          <span className="grid size-9 place-items-center rounded-[10px] bg-[hsl(var(--primary))] text-[hsl(var(--accent))] shadow-[0_7px_14px_hsl(184_44%_14%/.14)]">
            <ShieldCheck size={18} strokeWidth={2.2} />
          </span>
          <span className="font-display text-[17px] font-bold tracking-[0.16em] text-[hsl(var(--primary))]">PRAMAAN</span>
        </a>
        
        <button
          type="button"
          onClick={scrollToStandardDevices}
          className="group inline-flex items-center gap-2 rounded-full bg-[hsl(var(--primary))] px-5 py-2.5 text-[12px] font-bold text-[hsl(var(--primary-foreground))] shadow-[0_4px_14px_hsl(184_44%_14%/.12)] transition-all hover:-translate-y-0.5 hover:bg-[hsl(184_44%_20%)]"
          data-testid="button-navbar-get-started"
        >
          Add device
          <ArrowRight size={14} className="transition-transform group-hover:translate-x-0.5" />
        </button>
      </div>
    </header>
  );
}
