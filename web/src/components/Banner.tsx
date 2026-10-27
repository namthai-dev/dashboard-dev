import type { ReactNode } from "react";

type BannerTone = "info" | "success" | "warning" | "error";

interface BannerProps {
  tone?: BannerTone;
  children: ReactNode;
}

export function Banner({ tone = "info", children }: BannerProps) {
  return (
    <div
      className={`banner banner--${tone}`}
      role={tone === "error" ? "alert" : "status"}
    >
      {children}
    </div>
  );
}
