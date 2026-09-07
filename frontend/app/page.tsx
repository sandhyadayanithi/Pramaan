'use client';

import { GetStarted } from '@/components/GetStarted';
import { Hero } from '@/components/Hero';
import { HowItWorks } from '@/components/HowItWorks';
import { Navbar } from '@/components/Navbar';

export default function Page() {
  return (
    <div className="noise-layer pramaan-shell min-h-[100dvh] overflow-x-hidden">
      <Navbar />
      <main>
        <Hero />
        <GetStarted />
        <HowItWorks />
      </main>
    </div>
  );
}