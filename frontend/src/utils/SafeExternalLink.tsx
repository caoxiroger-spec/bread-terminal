"use client";

import type { ReactNode } from "react";
import { safeExternalUrl } from "./url";

type SafeExternalLinkProps = {
  url?: string | null;
  children: ReactNode;
  className?: string;
};

export function SafeExternalLink({ url, children, className }: SafeExternalLinkProps) {
  const href = safeExternalUrl(url);
  if (!href) {
    return <span className={className}>{children}</span>;
  }
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={className}>
      {children}
    </a>
  );
}
