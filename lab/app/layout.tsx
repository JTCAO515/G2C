import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Lio Lab',
  description: 'Lio 自训练工作台',
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
