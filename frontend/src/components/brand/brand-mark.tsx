import { useId } from "react";

import { cn } from "@/lib/utils";

/**
 * MedSignal mark: a network brain (connected nodes) around a medical cross.
 * Vector redraw of the project logo; every part uses `currentColor`, so the colour
 * follows the theme. Default colour is the logo blue (`text-brand-logo`).
 */
export function BrandMark({ className, title }: { className?: string; title?: string }) {
  const maskId = `ms-logo-${useId().replace(/:/g, "")}`;
  return (
    <svg
      viewBox="205 170 1300 1300"
      xmlns="http://www.w3.org/2000/svg"
      className={cn("size-8 shrink-0 text-brand-logo", className)}
      role={title ? "img" : undefined}
      aria-hidden={title ? undefined : true}
    >
      {title ? <title>{title}</title> : null}
      <defs>
        <mask id={maskId} maskUnits="userSpaceOnUse" x="150" y="150" width="1400" height="1400">
          <rect x="150" y="150" width="1400" height="1400" fill="white" />
          {/* Gap around the cross so the network lines stop short of it. */}
          <path d="M790 517h133a12 12 0 0 1 12 12v146h145a12 12 0 0 1 12 12v131a12 12 0 0 1-12 12H935v146a12 12 0 0 1-12 12H790a12 12 0 0 1-12-12V830H634a12 12 0 0 1-12-12V687a12 12 0 0 1 12-12h144V529a12 12 0 0 1 12-12Z" fill="black" stroke="black" strokeWidth="64" strokeLinejoin="round" />
        </mask>
      </defs>
      <g mask={`url(#${maskId})`} stroke="currentColor" strokeWidth="38" strokeLinecap="round" strokeLinejoin="round" fill="none">
        <path d="M272 660 L400 445 L637 307 L910 272 L1210 375 L1355 540 L1455 800 L1380 955 L1275 1115 L1170 1150 L1115 1325 L850 1090 L790 1110 L580 1050 L530 935 L330 895 L272 660Z" />
        <path d="M637 307 L790 428 M790 428 L910 272 M790 428 L593 575 M637 307 L593 575 M400 445 L593 575 M593 575 L272 660 M593 575 L437 770 M272 660 L437 770 M437 770 L330 895 M437 770 L530 935 M437 770 L857 752 M593 575 L857 752 M790 428 L857 752 M790 428 L1065 555 M910 272 L1065 555 M1210 375 L1065 555 M1065 555 L1355 540 M1065 555 L857 752 M1065 555 L1240 755 M1355 540 L1240 755 M1240 755 L1455 800 M1240 755 L857 752 M1240 755 L1135 995 M1240 755 L1380 955 M857 752 L1135 995 M1135 995 L1380 955 M1135 995 L1040 1140 M1135 995 L850 1090 M1040 1140 L1115 1325 M1040 1140 L1170 1150 M857 752 L580 1050 M857 752 L530 935 M857 752 L850 1090" />
      </g>
      <g mask={`url(#${maskId})`} fill="currentColor">
        <circle cx="637" cy="307" r="40" />
        <circle cx="910" cy="272" r="40" />
        <circle cx="790" cy="428" r="36" />
        <circle cx="593" cy="575" r="36" />
        <circle cx="272" cy="660" r="40" />
        <circle cx="437" cy="770" r="36" />
        <circle cx="1065" cy="555" r="36" />
        <circle cx="1355" cy="540" r="40" />
        <circle cx="1240" cy="755" r="36" />
        <circle cx="1135" cy="995" r="36" />
        <circle cx="1380" cy="955" r="40" />
        <circle cx="1040" cy="1140" r="36" />
      </g>
      <path d="M790 517h133a12 12 0 0 1 12 12v146h145a12 12 0 0 1 12 12v131a12 12 0 0 1-12 12H935v146a12 12 0 0 1-12 12H790a12 12 0 0 1-12-12V830H634a12 12 0 0 1-12-12V687a12 12 0 0 1 12-12h144V529a12 12 0 0 1 12-12Z" fill="currentColor" />
    </svg>
  );
}

export function BrandWordmark({
  className,
  accentClassName = "text-brand-logo",
}: {
  className?: string;
  accentClassName?: string;
}) {
  return (
    <span className={cn("text-[15px] font-semibold tracking-tight", className)}>
      Med<span className={accentClassName}>Signal</span>
    </span>
  );
}
