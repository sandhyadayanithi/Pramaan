import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Pramaan — Security compliance, made legible',
  description: 'AI-driven security compliance auditing for multi-vendor network infrastructure.',
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}