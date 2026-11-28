/* domain/propertyStatus.js — Rolls a property's individual checks up into one overall status.
 *
 * G6.2a D2: this is the ONLY source of a property's displayed status. Statuses are the four that already exist (verified, review, issue,
 * unchecked). "verified" requires every category to be exactly 'verified'; a missing category, a missing or non-string status, a wrong-case
 * or unknown value, or a missing verification object counts as 'unchecked' ("Not Checked"), so it can never read as verified. */
import { CATS, STATUS_META } from '../data/properties.js';

const KNOWN = Object.freeze(['verified', 'review', 'issue', 'unchecked']);
/** Colour tone for each status (the existing tone-ok / tone-warn / tone-bad / tone-mute classes). */
export const STATUS_TONE = Object.freeze({ verified: 'ok', review: 'warn', issue: 'bad', unchecked: 'mute' });

/** One of the four known statuses, or 'unchecked' for anything else (undefined, null, wrong case, objects, prototype names ...). */
export function safeStatus(s){ return typeof s === 'string' && KNOWN.includes(s) ? s : 'unchecked'; }
export function statusMeta(s){ return STATUS_META[safeStatus(s)]; }
export function statusTone(s){ return STATUS_TONE[safeStatus(s)]; }

/** Status of one category of a property, tolerant of a missing verification object, category or status. */
export function categoryStatus(p, key){
  const v = p && p.verification;
  const entry = v && typeof v === 'object' ? v[key] : undefined;
  return safeStatus(entry && typeof entry === 'object' ? entry.status : undefined);
}

export function overallStatus(p){
  const vals = CATS.map(c=>categoryStatus(p, c[0]));
  if(vals.includes('issue')) return 'issue';
  if(vals.includes('review')) return 'review';
  if(vals.every(v=>v==='verified')) return 'verified';
  return 'unchecked';
}
