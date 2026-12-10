import { createFileRoute, redirect } from "@tanstack/react-router";

export const Route = createFileRoute("/dmm-mappings")({
  beforeLoad: () => {
    throw redirect({ to: "/uncensored-mappings" });
  },
  component: () => null,
});
