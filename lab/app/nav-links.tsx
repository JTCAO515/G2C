'use client';
// The top menu. It marks the page you are on, and on a phone, where the menu is one row you swipe sideways,
// it scrolls that page's name into view.
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useRef } from 'react';

export type NavItem = { href: string; label: string; hint: string };

export function NavLinks({ items }: { items: NavItem[] }) {
  const path = usePathname();
  const ref = useRef<HTMLElement>(null);
  const isActive = (href: string) => (href === '/' ? path === '/' : path === href || path.startsWith(`${href}/`));
  useEffect(() => {
    const nav = ref.current;
    const active = nav?.querySelector<HTMLElement>('[aria-current="page"]');
    if (!nav || !active || nav.scrollWidth <= nav.clientWidth) return;
    nav.scrollLeft = active.offsetLeft - (nav.clientWidth - active.offsetWidth) / 2;
  }, [path]);
  return (
    <nav ref={ref}>
      {items.map((item) => (
        <Link key={item.href} href={item.href} title={item.hint} aria-current={isActive(item.href) ? 'page' : undefined}>
          {item.label}
        </Link>
      ))}
    </nav>
  );
}
