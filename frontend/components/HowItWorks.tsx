import {
  BookOpen,
  Cable,
  CheckCircle,
  FileSearch,
  MonitorCheck,
  PlugZap,
} from 'lucide-react';

const STEPS = [
  {
    number: '01',
    icon: MonitorCheck,
    title: 'Choose a Device',
    body: 'Select a standard reference device that represents your intended security baseline, or connect an external device you own over SSH.',
  },
  {
    number: '02',
    icon: BookOpen,
    title: 'Load the Security Dictionary',
    body: 'Pramaan maps your device\'s controls to a vendor-agnostic security dictionary — canonical names, expected values, and compliance semantics built in.',
  },
  {
    number: '03',
    icon: PlugZap,
    title: 'Connect & Collect',
    body: 'The audit agent connects to the device, runs targeted show-commands over SSH, and captures the live running configuration as structured evidence.',
  },
  {
    number: '04',
    icon: FileSearch,
    title: 'Normalize Evidence',
    body: 'Raw configuration output is parsed, normalised, and matched back to canonical control names with source references so every finding is fully traceable.',
  },
  {
    number: '05',
    icon: Cable,
    title: 'Evaluate Compliance',
    body: 'The compliance engine compares each actual value against the required value. Each control is marked PASSED, CONTRADICTION, or UNVERIFIED — no ambiguity.',
  },
  {
    number: '06',
    icon: CheckCircle,
    title: 'Review & Decide',
    body: 'Accept or reject each finding. When the review is complete, Pramaan produces a signed audit record: APPROVED, NEEDS REVIEW, or INCOMPATIBLE.',
  },
] as const;

export function HowItWorks() {
  return (
    <section
      id="how-it-works"
      className="border-y border-[hsl(var(--border))] bg-[hsl(var(--background))]"
    >
      <div className="mx-auto max-w-[1240px] px-5 py-20 sm:px-8 lg:px-10 lg:py-28">
        {/* Header */}
        <div className="mb-14">
          <div className="eyebrow mb-5 flex items-center gap-2">
            <span className="size-1.5 rounded-full bg-[hsl(var(--accent-foreground))]" />
            How Pramaan works
          </div>
          <h2 className="max-w-[640px] font-display text-[clamp(2.4rem,4.5vw,4.4rem)] font-bold leading-[.96] tracking-[-.07em] text-[hsl(var(--primary))]">
            From device to{' '}
            <span className="text-[hsl(var(--muted-foreground)/.46)]">
              compliance record.
            </span>
          </h2>
          <p className="mt-6 max-w-[480px] text-[15px] leading-7 text-[hsl(var(--muted-foreground))]">
            A repeatable six-step pipeline that turns raw device configuration into an auditable, traceable compliance result.
          </p>
        </div>

        {/* Step grid */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {STEPS.map(({ number, icon: Icon, title, body }) => (
            <div
              key={number}
              className="group relative rounded-[20px] border border-[hsl(var(--card-border))] bg-[hsl(var(--card))] p-6 shadow-[var(--shadow-sm)] transition-all duration-200 hover:-translate-y-0.5 hover:shadow-[var(--shadow-md)]"
            >
              {/* Step number watermark */}
              <div className="pointer-events-none absolute right-5 top-4 font-display text-[3.5rem] font-bold leading-none tracking-[-0.06em] text-[hsl(var(--primary)/.05)] select-none">
                {number}
              </div>

              {/* Icon */}
              <div className="mb-5 grid size-10 place-items-center rounded-[10px] bg-[hsl(var(--accent)/.18)] text-[hsl(var(--primary))] transition-colors group-hover:bg-[hsl(var(--accent)/.28)]">
                <Icon size={18} strokeWidth={1.8} />
              </div>

              {/* Step label */}
              <div className="mb-2 font-mono text-[10px] uppercase tracking-widest text-[hsl(var(--accent-foreground))]">
                step {number}
              </div>

              {/* Title */}
              <div className="mb-2.5 font-display text-[16px] font-bold leading-snug text-[hsl(var(--primary))]">
                {title}
              </div>

              {/* Body */}
              <p className="text-[13px] leading-6 text-[hsl(var(--muted-foreground))]">
                {body}
              </p>
            </div>
          ))}
        </div>

        {/* Outcome strip */}
        <div className="mt-10 flex flex-wrap items-center justify-center gap-3 rounded-[16px] border border-[hsl(var(--card-border))] bg-[hsl(var(--card))] px-6 py-4">
          <span className="font-mono text-[10px] uppercase tracking-widest text-[hsl(var(--muted-foreground))]">
            possible outcomes
          </span>
          <span className="h-3 w-px bg-[hsl(var(--border))]" />
          <span className="flex items-center gap-1.5 font-mono text-[11px] font-bold text-emerald-600">
            <span className="size-1.5 rounded-full bg-emerald-500" />
            PASSED
          </span>
          <span className="font-mono text-[11px] text-[hsl(var(--muted-foreground)/.4)]">·</span>
          <span className="flex items-center gap-1.5 font-mono text-[11px] font-bold text-rose-600">
            <span className="size-1.5 rounded-full bg-rose-500" />
            CONTRADICTION
          </span>
          <span className="font-mono text-[11px] text-[hsl(var(--muted-foreground)/.4)]">·</span>
          <span className="flex items-center gap-1.5 font-mono text-[11px] font-bold text-amber-600">
            <span className="size-1.5 rounded-full bg-amber-500" />
            UNVERIFIED
          </span>
        </div>
      </div>
    </section>
  );
}
