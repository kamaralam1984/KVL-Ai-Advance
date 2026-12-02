import Link from "next/link";

export default function NotFound() {
  return (
    <main className="flex min-h-dvh items-center justify-center p-6">
      <div className="max-w-md text-center">
        <p className="font-mono text-sm text-shell-muted">404</p>
        <h1 className="mt-2 text-xl font-semibold text-shell-text">Page not found</h1>
        <p className="mt-2 text-sm text-shell-muted">The page you requested does not exist.</p>
        <Link
          href="/control-center"
          className="mt-5 inline-flex h-9 items-center rounded-[var(--radius-sm)] kvl-key kvl-key-gold px-4 text-sm font-medium "
        >
          Go to Control Center
        </Link>
      </div>
    </main>
  );
}
