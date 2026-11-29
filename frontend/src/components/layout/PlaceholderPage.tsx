import Link from "next/link";
import { LayoutDashboard, Construction, ArrowLeft } from "lucide-react";

interface PlaceholderPageProps {
  title: string;
  subtitle?: string;
  path: string;
}

export default function PlaceholderPage({ title, subtitle, path }: PlaceholderPageProps) {
  return (
    <div className="phone-placeholder min-h-[calc(100vh-3.5rem)] flex flex-col items-center justify-center px-6">
      <div className="panel max-w-md w-full p-8 text-center">
        <div className="w-14 h-14 mx-auto rounded-full bg-terminal-accent/10 flex items-center justify-center text-terminal-accent mb-4">
          <Construction className="w-7 h-7" />
        </div>
        <h1 className="text-lg font-semibold text-terminal-text mb-2">{title}</h1>
        {subtitle && (
          <p className="text-sm text-terminal-muted mb-4">{subtitle}</p>
        )}
        <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded bg-terminal-bg border border-terminal-border text-xs text-terminal-muted font-mono mb-6">
          {path}
        </div>
        <div className="flex items-center justify-center gap-3">
          <Link
            href="/"
            className="inline-flex items-center gap-2 px-4 py-2 rounded bg-terminal-accent text-white text-xs font-medium hover:bg-terminal-accent/90 transition-colors"
          >
            <LayoutDashboard className="w-3.5 h-3.5" />
            返回 Dashboard
          </Link>
          <Link
            href="/"
            className="inline-flex items-center gap-2 px-4 py-2 rounded border border-terminal-border text-terminal-text text-xs font-medium hover:bg-terminal-panelHover transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            首页
          </Link>
        </div>
      </div>
    </div>
  );
}
