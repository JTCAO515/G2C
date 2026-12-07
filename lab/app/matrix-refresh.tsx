'use client';

import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

export function MatrixRefresh() {
  const router = useRouter();
  useEffect(() => {
    const timer = setInterval(() => router.refresh(), 8000);
    return () => clearInterval(timer);
  }, [router]);
  return null;
}
