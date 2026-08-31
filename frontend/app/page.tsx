'use client';

import { GetStarted } from '@/components/GetStarted';
import { Hero } from '@/components/Hero';
import { Navbar } from '@/components/Navbar';

export default function Page() {
  return (
    <div className="noise-layer pramaan-shell min-h-[100dvh] overflow-x-hidden">
      <Navbar />
      <main>
        <Hero />
        <GetStarted />
        <section id="approach" className="mx-auto max-w-[1240px] px-5 py-20 sm:px-8 lg:px-10 lg:py-28">
          <div className="eyebrow mb-5">Pramaan / approach</div>
          <h2 className="max-w-[760px] font-display text-[clamp(2.4rem,5vw,5rem)] font-bold leading-[.96] tracking-[-.07em] text-[hsl(var(--primary))]">
            Evidence that makes security decisions easier to defend.
          </h2>
        </section>
      </main>
    </div>
  );
}