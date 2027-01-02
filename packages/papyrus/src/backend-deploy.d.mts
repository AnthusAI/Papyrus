/** Minutes the build keeps for the frontend build and the steps around the backend deploy. */
export const RESERVED_MINUTES: number;
/** Minutes a backend deploy may plan for: the build's AWS credentials last one hour (a chained role is capped there). */
export const CREDENTIAL_CEILING_MINUTES: number;
