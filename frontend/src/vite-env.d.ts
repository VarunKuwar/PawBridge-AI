/// <reference types="vite/client" />

declare module "lucide-react" {
  import type { ForwardRefExoticComponent, RefAttributes, SVGProps } from "react";
  export type LucideProps = SVGProps<SVGSVGElement> & { size?: string | number; strokeWidth?: string | number };
  export type LucideIcon = ForwardRefExoticComponent<LucideProps & RefAttributes<SVGSVGElement>>;
  export const Activity: LucideIcon;
  export const AlertTriangle: LucideIcon;
  export const Building2: LucideIcon;
  export const Calendar: LucideIcon;
  export const CalendarCheck: LucideIcon;
  export const Check: LucideIcon;
  export const CheckCircle2: LucideIcon;
  export const Cpu: LucideIcon;
  export const DollarSign: LucideIcon;
  export const FileText: LucideIcon;
  export const Filter: LucideIcon;
  export const FlaskConical: LucideIcon;
  export const Gauge: LucideIcon;
  export const Hand: LucideIcon;
  export const Heart: LucideIcon;
  export const Layers: LucideIcon;
  export const MapPin: LucideIcon;
  export const Mic: LucideIcon;
  export const MicOff: LucideIcon;
  export const PawPrint: LucideIcon;
  export const PhoneCall: LucideIcon;
  export const Plus: LucideIcon;
  export const Rocket: LucideIcon;
  export const RotateCcw: LucideIcon;
  export const Search: LucideIcon;
  export const Send: LucideIcon;
  export const ShieldAlert: LucideIcon;
  export const ShieldCheck: LucideIcon;
  export const Sparkles: LucideIcon;
  export const Stethoscope: LucideIcon;
  export const Syringe: LucideIcon;
  export const Volume2: LucideIcon;
  export const VolumeX: LucideIcon;
  export const X: LucideIcon;
  export const Zap: LucideIcon;
}
