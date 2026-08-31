'use client';

import React from 'react';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';

interface AuditHeaderProps {
  completedCount: number;
  totalCount: number;
}

export function AuditHeader({ completedCount, totalCount }: AuditHeaderProps) {
  const currentStep = Math.min(completedCount + 1, totalCount);

  return (
    <header className="border-b border-zinc-800/80 bg-zinc-950 px-4 py-3">
      <div className="mx-auto flex max-w-2xl items-center justify-between">
        <div className="flex items-center gap-3">
          <Link
            href="/"
            className="text-zinc-400 hover:text-zinc-200 transition-colors p-1"
            title="Back"
          >
            <ArrowLeft size={16} />
          </Link>
          <span className="font-mono text-sm font-bold tracking-wider text-zinc-100">
            PRAMAAN
          </span>
          <span className="text-zinc-600 text-xs">/</span>
          <span className="text-xs text-zinc-400">Remediation</span>
        </div>

        <div className="flex items-center gap-4 text-xs font-mono">
          <span className="text-zinc-400">
            {completedCount === totalCount ? (
              <span className="text-emerald-400">Complete</span>
            ) : (
              <span>
                Finding <strong className="text-zinc-200">{currentStep}</strong> of {totalCount}
              </span>
            )}
          </span>

          <Link
            href="/"
            className="text-zinc-500 hover:text-zinc-300 transition-colors"
          >
            Exit
          </Link>
        </div>
      </div>
    </header>
  );
}
