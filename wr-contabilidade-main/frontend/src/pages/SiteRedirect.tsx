import { useEffect } from "react";

// Full-page navigation to a static file (public/wr) or another app route.
export default function SiteRedirect({ to }: { to: string }) {
  useEffect(() => {
    window.location.replace(to);
  }, [to]);
  return <div className="min-h-screen bg-[#f6f5f0]" data-testid="site-redirect" />;
}
