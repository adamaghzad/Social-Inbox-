/* Types partagés — Social Inbox */

export type Risk = "Faible" | "Moyen" | "Élevé" | "Critique";
export type Channel = "email" | "whatsapp" | "telegram" | "facebook";
export type MsgStatus =
  | "À valider"
  | "2e validation requise"
  | "Escaladé"
  | "Rejeté"
  | (string & {});
export type Phase = "skel" | "score" | "typing" | "ready" | undefined;

export interface Attachment {
  id?: string;
  av_status?: string;
  error?: string | null;
  type: "photo" | "pdf" | string;
  name: string;
  meta: string;
  extracted?: string;
}

export interface ApprovedTemplate {
  name: string;
  language: string;
  text: string;
  components: unknown[];
  parts?: { type: string; text: string }[];
}

export interface Draft {
  template?: ApprovedTemplate | null;
  origin?: "manual" | "ai";
  id?: string | null;
  version?: number;
  status?: string;
  missing?: string[];
  confidence: number;
  text: string;
  alt: string;
  sources: string[];
}

export interface Analysis {
  reasons: string[];
  commitments: string[];
  sla: { target: string; remaining: string; pct: number };
  required: string;
}

export interface Message {
  conversation_id?: string;
  approvedTemplates?: ApprovedTemplate[];
  serviceWindowUntil?: string;
  processingError?: string | null;
  id: string;
  sender: string;
  contact: string;
  channel: Channel;
  time: string;
  order: string | null;
  status: MsgStatus;
  preview: string;
  text: string;
  category: string;
  risk: Risk;
  riskScore: number;
  tags: { label: string; score: number }[];
  analysis: Analysis;
  draft: Draft;
  attachments: Attachment[];
  outgoing: string[];
  _phase?: Phase;
  _touched?: boolean;
}

export interface Category {
  version?: number;
  assignee_id?: string | null;
  id: string;
  name: string;
  count: number;
  risk: Risk;
  attachments: string[];
  desc: string;
  kw: string[];
  pos: string[];
  neg: string[];
  actions: {
    label: boolean; assign: boolean; extract: boolean;
    draft: boolean; notify: boolean; autosend: boolean;
  };
}

export interface SpamRow {
  id: string;
  from: string;
  channel: Channel;
  score: number;
  reason: string;
  note?: string;
}

export interface Candidate {
  message_id?: string;
  id: string;
  name: string;
  school: string;
  skills: string[];
  type: string;
  duration: string;
  availability: string;
  channel: Channel;
  status: string;
  formation: string;
  languages: string[];
  contact: string;
  files: { n: string; m: string }[];
}

export interface HardRule { id: string; cond: string; to: string; on: boolean }

export interface JobState {
  phase: "idle" | "running" | "done" | "applied";
  auto: boolean;
  progress: number;
  count: number;
  applied: boolean;
}
