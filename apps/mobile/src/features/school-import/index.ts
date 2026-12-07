export { buildDetailScript, buildInjectedScript, buildOpenItemScript } from './pageScript';
export { parsePageMessage } from './message';
export {
  defaultSelection,
  detailKindLabel,
  FALLBACK_MESSAGE,
  formatDue,
  keyFields,
  savedMessage,
  toImportRequest,
  visibleFields,
} from './preview';
export { DetailReader, detailTargets, withDetails } from './detailFlow';
export {
  getConnectedSchools,
  getLastImports,
  markSchoolConnected,
  markSchoolDisconnected,
  markSchoolImported,
} from './connected';
export {
  lastImportText,
  schoolStatusKey,
  useRefreshSchoolStatus,
  useSchoolStatus,
  type SchoolStatus,
} from './status';
export { outcomeOf, timeoutOutcome, type FailReason, type ReadOutcome } from './flow';
export { getSchoolAdapter, SCHOOL_ADAPTERS } from './registry';
export { SchoolDisconnect } from './SchoolDisconnect';
export type { ImportDetail, ImportItem, PageMessage, SchoolAdapter } from './types';
