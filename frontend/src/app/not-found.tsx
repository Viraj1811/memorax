import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="space-y-4 py-12">
      <h1 className="font-display text-3xl font-semibold">Page not found</h1>
      <p className="text-muted-foreground">
        This address does not match any page in the console.
      </p>
      <Link href="/" className={buttonVariants({ variant: "outline" })}>
        Back to overview
      </Link>
    </div>
  );
}
