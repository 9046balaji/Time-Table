/**
 * Shared motion tokens and spring presets (per motion-foundations skill).
 * All motion durations, easings, distances, and springs come from here.
 */

export const motionTokens = {
  duration: {
    instant: 0.08,
    fast: 0.18,
    normal: 0.32,
    slow: 0.55,
  },
  easing: {
    smooth: [0.22, 1, 0.36, 1] as const,
    sharp: [0.4, 0, 0.2, 1] as const,
    linear: [0, 0, 1, 1] as const,
  },
  distance: {
    xs: 4,
    sm: 8,
    md: 12,
    lg: 20,
  },
  scale: {
    subtle: 0.99,
    press: 0.98,
    pop: 1.015,
  },
} as const;

export const springs = {
  snappy: { type: 'spring' as const, stiffness: 320, damping: 30 },
  gentle: { type: 'spring' as const, stiffness: 180, damping: 22 },
  instant: { type: 'spring' as const, stiffness: 600, damping: 35 },
} as const;

export const staggerContainer = {
  hidden: {},
  visible: {
    transition: {
      staggerChildren: 0.055,
      delayChildren: 0.02,
    },
  },
};

export const staggerItem = {
  hidden: { opacity: 0, y: motionTokens.distance.sm },
  visible: {
    opacity: 1,
    y: 0,
    transition: {
      duration: motionTokens.duration.normal,
      ease: motionTokens.easing.smooth,
    },
  },
};
