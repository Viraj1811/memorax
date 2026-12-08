"use client";

import { useEffect } from "react";

import { ErrorState } from "@/components/feedback/error-state";

export default function RouteError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <ErrorState
      title="This page failed to load"
      message="An unexpected error occurred while rendering the page. Try again; if it keeps happening, check the browser console."
      onRetry={reset}
    />
  );
}
