import Link from "next/link";

export function Nav() {
  return (
    <nav className="top" aria-label="Principal">
      <Link href="/" className="brand">
        Magistrate
      </Link>
      <Link href="/">Suítes</Link>
    </nav>
  );
}
