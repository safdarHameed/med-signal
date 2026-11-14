/**
 * Central brand & application identity. Import from here rather than
 * hard-coding the product name so the final brand rollout is a one-file change.
 */
export const siteConfig = {
  name: "MedSignal",
  tagline: "AI-Powered Clinical Intelligence & Early Warning",
  description:
    "MedSignal helps clinicians identify potential patient deterioration earlier by combining observation data, data-quality assessment, clinical risk signals and explainable AI-assisted reasoning.",
  disclaimer:
    "Research and hackathon prototype. Not a clinically validated medical device. MedSignal does not diagnose patients or recommend treatment.",
  version: "0.1.0",
} as const;

export type SiteConfig = typeof siteConfig;
