import axios from 'axios';

export const apiOrigin = window.location.origin;

const api = axios.create({
  baseURL: `${apiOrigin}/api`,
});

export default api;

export function engramAudioUrl(meetingId: string) {
  return `${apiOrigin}/api/engram/meetings/${encodeURIComponent(meetingId)}/audio`;
}

export interface Message {
  role: string;
  content: string;
  timestamp: string;
  // Real wiki pages associated with admitted initial evidence, not loaded page text.
  loaded_pages?: LoadedPage[];
  tool_events?: ToolEvent[];
  retrieval_trace?: RetrievalTrace;
  memory_workspace?: MemoryWorkspace;
  coverage?: {
    unread_conversation_updates: number;
    tool_errors: Array<{ tool: string; error: string }>;
  };
}

export interface RetrievalTrace {
  strategy: string;
  embedding_model: string;
  candidate_limit: number;
  candidates: Array<{
    rank: number;
    claim_id: string;
    memory_tier: string;
    owner_entity_id?: string | null;
    score?: number | null;
    decision?: {
      disposition: 'include' | 'exclude';
      reason?: string;
    } | null;
  }>;
  selected_claim_ids: string[];
  rendered_claim_ids: string[];
  selection_error?: string | null;
  supported_aspects?: string[];
  remaining_gaps?: string[];
}

export interface ToolEvent {
  tool_name: string;
  arguments: Record<string, unknown>;
  result: string;
  failed?: boolean;
  metadata?: Record<string, unknown>;
}

export interface MemoryEvidenceRecord {
  revision: number;
  record_id: string;
  record_type: 'claim' | 'fact';
  statement: string;
  subject_entity_id?: string | null;
  subject_name?: string | null;
  subjects?: Array<{ entity_id: string; name: string; role: string; aliases: string[] }>;
  claim_ids: string[];
  state?: string | null;
  pin_ids?: string[];
}

export interface MemoryPin {
  pin_id: string;
  claim_id: string;
  session_id: string | null;
  created_at: string;
  current_claims: Array<{ claim_id: string; text: string }>;
}

export interface MemoryEvidenceSource {
  revision: number;
  source_id: string;
  conversation_time: string;
  status: string;
  retraction_reason?: string | null;
  citations: Array<{ claim_id: string; segment_ids: string[] }>;
  segments: Array<{
    segment_id: string;
    relationship: 'cited' | 'context';
    speaker?: string | null;
    content: string;
    index: number;
  }>;
}

export interface MemoryWorkspaceOperation {
  sequence: number;
  tool_name: 'memory_search' | 'memory_sources';
  status: 'complete' | 'failed';
  query?: string | null;
  requested_claim_ids: string[];
  added_record_ids: string[];
  added_source_ids: string[];
  error?: string | null;
}

export interface MemoryWorkspace {
  revision: number;
  request: string;
  evidence: {
    records: MemoryEvidenceRecord[];
    sources: MemoryEvidenceSource[];
    more_available: boolean;
  };
  operations: MemoryWorkspaceOperation[];
  remaining_searches: number;
  remaining_evidence_tokens: number;
  last_operation_status: 'none' | 'complete' | 'failed';
}

export interface LoadedPage {
  slug: string;
  title: string;
  version: number;
}

export interface Session {
  id: string;
  query: string;
  transcript?: Message[];
}

export type PageType = string;

export interface OntologySection {
  key: string;
  title: string;
  description: string;
}

export interface EntityTypeOntology {
  key: PageType;
  label: string;
  plural_label: string;
  description: string;
  discoverable: boolean;
  sections: OntologySection[];
}

export interface MemoryOntology {
  claim_types: string[];
  entity_types: EntityTypeOntology[];
}

export interface WikiPage {
  slug: string;
  title: string;
  content?: string;
  version?: number;
  page_type: PageType | null;
  tags: string[];
  related?: { target: string; relation: string }[];
  update_log?: { version: number; reason: string; date: string }[];
  source_log_entries?: string[];
  entity_id: string;
  entity_status: 'active' | 'archived' | 'merged';
  aliases: string[];
  sections?: WikiSection[];
  redirected_from?: string;
}

export interface WikiSourceReference {
  source_id: string;
  segment_ids: string[];
  raw_log_entry_id?: string | null;
  speaker?: string | null;
}

export interface WikiFactItem {
  kind: 'fact';
  fact_id: string;
  text: string;
  claim_ids: string[];
  canonical_owner_entity_ids: string[];
  canonical_linked_entity_ids: string[];
  projection: 'canonical' | 'shared_endpoint';
  relationship_kind: 'project_role' | null;
  synthesis_origin: 'claim' | 'model' | 'manual';
  memory_state: 'current' | 'history';
  prominence: 'briefing' | 'detail';
  synthesis_confidence: number;
  synthesis_reason: string;
  manual_text: boolean;
  qualifiers: string[];
  evidence_modality: string;
  event_time?: string | null;
  temporal_evidence: {
    expression: string;
    target: string;
    evidence_segment_id: string;
    anchor_segment_id: string | null;
    anchor: string | null;
    reference_reason: string | null;
    resolution_error: string | null;
    role?: string;
    start?: string | null;
    end?: string | null;
    status?: string;
    certainty?: string;
  }[];
  sources: WikiSourceReference[];
  links: { entity_id: string; slug: string; title: string }[];
  authoritative: boolean;
  reconciliation_proposal_ids: string[];
}

export interface WikiLinkItem {
  kind: 'link';
  entity_id: string;
  slug: string;
  title: string;
  entity_type: PageType;
}

export interface WikiEncounterItem {
  kind: 'encounter';
  encounter_id: string;
  text: string;
  source_id: string;
  raw_log_entry_id?: string | null;
  event_time?: string | null;
}

export interface WikiSection {
  key: string;
  title: string;
  items: (WikiFactItem | WikiLinkItem | WikiEncounterItem)[];
}

export interface EntityRecord {
  entity_id: string;
  entity_type: PageType;
  title: string;
  slug: string;
  aliases: string[];
  status: 'active' | 'archived' | 'merged';
  materialization_state: 'provisional' | 'materialized';
  created_at: string;
  updated_at: string;
  merged_into_entity_id?: string | null;
}

export interface ClaimPlacementArtifact {
  claim_id: string;
  owner_entity_id?: string | null;
  section_key?: string | null;
  linked_entity_ids: string[];
  status: 'placed' | 'deferred';
  reason: string;
  created_at: string;
  updated_at: string;
  identity_blocker_ids: string[];
}

export interface OrganizationProposalArtifact {
  proposal_id: string;
  proposal_type: 'assign_claim' | 'merge_entities';
  explanation: string;
  confidence: number;
  created_at: string;
  claim_id?: string | null;
  proposed_owner_entity_id?: string | null;
  proposed_section_key?: string | null;
  proposed_new_entity_type?: PageType | null;
  proposed_new_entity_title?: string | null;
  source_entity_id?: string | null;
  target_entity_id?: string | null;
  status: 'pending' | 'rejected' | 'applied' | 'stale';
  reviewer_note?: string | null;
}

export interface LogFile {
  filename: string;
  content?: string;
}

export interface ChatEpisodeState {
  session_id: string;
  query: string;
  transcript_turns: number;
  captured_turns: number;
}

export interface ArtifactSourceSegment {
  segment_id: string;
  index: number;
  content: string;
  speaker?: string | null;
  role?: string | null;
  timestamp?: string | null;
  start_seconds?: number | null;
  end_seconds?: number | null;
  metadata: Record<string, unknown>;
}

export interface ArtifactSourceSummary {
  source_id: string;
  source_type: string;
  session_id: string;
  recorded_at: string;
  occurred_at?: string | null;
  participants: string[];
  segment_count: number;
  status: 'active' | 'retracted';
  retracted_at?: string | null;
  retraction_reason?: string | null;
}

export interface ArtifactSource extends Omit<ArtifactSourceSummary, 'segment_count'> {
  raw_log_entry_id?: string | null;
  metadata: Record<string, unknown>;
  segments: ArtifactSourceSegment[];
  segment_accounting: Record<string, 'claimed' | 'source_only' | 'unaccounted'>;
}

export interface ClaimLifecycleResponse {
  claim_ids: string[];
  source_ids: string[];
  pages_updated: string[];
  pages_deleted: string[];
}

export interface EpisodeArtifactSummary {
  episode_id: string;
  source_id: string;
  source_type: string;
  occurred_at?: string | null;
  participants: string[];
  extraction_status: string;
  extraction_error?: string | null;
  segment_count: number;
  claim_count: number;
  source_only_segment_count: number;
}

export interface EpisodeArtifact {
  episode_id: string;
  source_id: string;
  source_type: string;
  occurred_at?: string | null;
  participants: string[];
  segment_ids: string[];
  claim_ids: string[];
  segment_dispositions: Array<{
    segment_id: string;
    disposition: 'claimed' | 'source_only';
    claim_ids: string[];
    reason?: string | null;
  }>;
  extraction_status: string;
  extraction_error?: string | null;
  extraction_batches: Array<{
    batch_id: string;
    status: string;
    attempt_count: number;
    last_error?: string | null;
    diagnostics: Record<string, unknown>;
    response?: Record<string, unknown> | null;
  }>;
}

export interface ClaimProvenanceArtifact {
  source_id: string;
  segment_ids: string[];
  raw_log_entry_id?: string | null;
  speaker?: string | null;
  evidence_type: string;
}

export interface MemoryClaimArtifact {
  claim_id: string;
  text: string;
  about: Record<string, string>[];
  provenance: ClaimProvenanceArtifact[];
  recorded_at: string;
  status: string;
  confidence: number;
  slot?: string | null;
  facets: Record<string, unknown>;
  links: Record<string, string>[];
  view_count?: number;
  identity_review_ids?: string[];
  claim_type: string;
  predicate?: string | null;
  evidence_modality: string;
  temporal_status: string;
  dream_disposition: string;
  dream_disposition_reason?: string | null;
  dream_run_id?: string | null;
  dream_disposition_at?: string | null;
  facts?: ConsolidatedFactArtifact[];
  scope_decisions?: ClaimScopeDecisionArtifact[];
  entity_references?: ClaimEntityReferenceArtifact[];
  reconsolidation_proposals?: ReconsolidationProposalArtifact[];
}

export interface MemoryClaimArtifactSummary {
  claim_id: string;
  text: string;
  recorded_at: string;
  status: string;
  claim_type: string;
  evidence_modality: string;
  dream_disposition: string;
  view_count?: number;
  identity_review_ids?: string[];
}

export interface ClaimScopeDecisionArtifact {
  decision_id: string;
  claim_id: string;
  owner_entity_id?: string | null;
  section_key?: string | null;
  linked_entity_ids: string[];
  supporting_claim_ids: string[];
  confidence: number;
  reason: string;
  origin: 'automatic' | 'manual' | 'review';
  dream_run_id?: string | null;
  status: 'active' | 'superseded' | 'proposed' | 'rejected';
  created_at: string;
  superseded_by_decision_id?: string | null;
  identity_blocker_ids: string[];
}

export interface ClaimEntityReferenceArtifact {
  reference_id: string;
  claim_id: string;
  role: string;
  surface?: string | null;
  entity_id?: string | null;
  confidence: number;
  reason: string;
  origin: string;
  dream_run_id: string;
  status: string;
  created_at: string;
}

export interface EntityResolutionDecisionArtifact {
  decision_id: string;
  decision_type: 'entity_creation' | 'participant_resolution';
  entity_id?: string | null;
  proposed_entity_type: PageType;
  proposed_title: string;
  source_ids: string[];
  supporting_claim_ids: string[];
  identity_evidence_claim_ids: string[];
  supporting_segment_ids: string[];
  confidence: number;
  reason: string;
  review_state: 'accepted' | 'review_required' | 'rejected';
  dream_run_id: string;
  created_at: string;
  proposed_scope?: 'independent' | 'component' | 'occurrence' | 'standalone_event' | 'context' | null;
  proposed_parent_entity_id?: string | null;
  proposed_page_state?: 'materialized' | 'provisional' | 'no_page' | null;
  proposed_aliases: string[];
  proposed_type_reason?: string | null;
  reviewer_note?: string | null;
  reviewed_at?: string | null;
  participant_ids?: string[];
}

export interface IdentityReviewEdits {
  entity_id: string;
  entity_type: PageType;
  title?: string;
  scope?: string;
  page_state?: string;
  claim_texts: Record<string, string>;
}

export interface ConsolidatedFactArtifact {
  fact_id: string;
  text: string;
  member_claim_ids: string[];
  owner_entity_id: string;
  section_key: string;
  state: 'current' | 'history';
  linked_entity_ids: string[];
  synthesis_origin: 'claim' | 'model' | 'manual';
  confidence: number;
  reason: string;
  created_at: string;
  updated_at: string;
  manual_text: boolean;
}

export interface ConsolidatedFactArtifactSummary {
  fact_id: string;
  text: string;
  owner_entity_id: string;
  section_key: string;
  state: 'current' | 'history';
  synthesis_origin: 'claim' | 'model' | 'manual';
  confidence: number;
  manual_text: boolean;
  member_claim_count: number;
  linked_entity_count: number;
}

export interface ConsolidatedFactDetail extends ConsolidatedFactArtifact {
  claims: MemoryClaimArtifact[];
  owner: EntityRecord;
  linked_entities: EntityRecord[];
}

export interface EntityArtifactDetail extends EntityRecord {
  claim_ids: string[];
  facts: ConsolidatedFactArtifact[];
  encounters: Record<string, unknown>[];
  resolution_decisions: EntityResolutionDecisionArtifact[];
  page?: { slug: string; exists: boolean } | null;
}

export interface DreamClaimDecisionArtifact {
  claim_id: string;
  evidence_id: string;
  source_id: string;
  raw_log_entry_id?: string | null;
  disposition: string;
  reason: string;
  page_slugs: string[];
}



export interface DreamRunArtifact {
  run_id: string;
  started_at: string;
  completed_at: string;
  status: string;
  source_ids: string[];
  completed_source_ids: string[];
  pending_source_ids: string[];
  pages_created: number;
  pages_updated: number;
  claim_decisions: DreamClaimDecisionArtifact[];
  failures: Record<string, string>[];
  warnings: Record<string, unknown>[];
  reconsolidation_proposal_ids: string[];
}

export interface DreamRunArtifactSummary {
  run_id: string;
  started_at: string;
  completed_at: string;
  status: string;
  source_count: number;
  decision_count: number;
  failure_count: number;
  pages_created: number;
  pages_updated: number;
}

export interface ReconsolidationProposalArtifact {
  proposal_id: string;
  incoming_claim_ids: string[];
  target_claim_ids: string[];
  proposed_relation: 'contradicts' | 'supersedes';
  explanation: string;
  confidence: number;
  dream_run_id: string;
  created_at: string;
  affected_entity_ids: string[];
  status: 'pending' | 'approved' | 'rejected' | 'applied' | 'stale';
  reviewer_note?: string | null;
  reviewed_at?: string | null;
  applied_at?: string | null;
  application_error?: string | null;
  durable_field?: string | null;
  prior_state?: string | null;
  incoming_state?: string | null;
  transition_evidence?: string | null;
}

export interface ArtifactCoverage {
  sources: number;
  episodes: number;
  claims: number;
  active_claims: number;
  suppressed_claims: number;
  segments: number;
  claimed_segments: number;
  segment_coverage: number;
  source_only_segments: number;
  accounted_segments: number;
  accounted_coverage: number;
  unassigned_segment_ids: string[];
  unaccounted_segment_ids: string[];
  unplaced_claim_ids: string[];
  unresolved_provenance_ids: string[];
  failed_episode_ids: string[];
  partial_episode_ids: string[];
}

export interface ArtifactOverview {
  coverage: ArtifactCoverage;
  lifecycle: {
    consolidated_facts: number;
    entities: number;
    wiki_pages: number;
  };
  short_term_memory: {
    pending_claims: number;
    deferred_claims: number;
    retryable_failures: number;
    total_claims: number;
    pending_sources: number;
  };
  projection: {
    page_assignments: number;
    assigned_claims: number;
    multi_page_claims: number;
    average_pages_per_claim: number;
    max_pages_per_claim: number;
  };
  integrity: {
    healthy: boolean;
    issues: Record<string, string[]>;
  };
  dream_audit: {
    runs: number;
    claim_dispositions: Record<string, number>;
  };
  reconsolidation_proposals: Record<string, number>;
  organization_proposals: Record<string, number>;
  review_inbox: {
    identity_decisions: number;
    organization_proposals: number;
    reconsolidation_proposals: number;
    provisional_entities: number;
  };
  archived_pages: number;
}

export interface StoredMemoryFile {
  filename: string;
  content: string;
}

export interface StoredMemoryFileSummary {
  filename: string;
  size: number;
}

export interface StoredMemoryFiles {
  wiki_index?: StoredMemoryFileSummary | null;
  archived_pages: StoredMemoryFileSummary[];
}

export interface EngramActionItem {
  owner?: string | null;
  task: string;
  due?: string | null;
}

export interface EngramSummary {
  summary: string;
  decisions: string[];
  action_items: EngramActionItem[];
  open_questions: string[];
}

export interface EngramSegment {
  id: number | null;
  meeting_id: string;
  segment_index: number;
  start_seconds: number;
  end_seconds: number;
  text: string;
  speaker?: string | null;
  display_speaker?: string | null;
  status: 'live' | 'final' | 'diarized';
  created_at: string | null;
}

export interface EngramMeeting {
  id: string;
  title: string;
  status: 'ready' | 'transcribing' | 'processing' | 'reviewing' | 'finalizing' | 'completed' | 'failed';
  created_at: string | null;
  started_at: string | null;
  ended_at: string | null;
  duration_seconds?: number | null;
  audio_path?: string | null;
  error?: string | null;
  warnings: Array<{ id: string; stage: 'diarization' | 'summary'; message: string; created_at: string; resolved_at: string | null }>;
  admission_started_at: string | null;
  memory_log_entry_id?: string | null;
  summary?: EngramSummary | null;
  speaker_names: Record<string, string>;
  segment_count: number;
  segments?: EngramSegment[];
}
