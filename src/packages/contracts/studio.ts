export type StudioContext = Readonly<{
  matchId: string;
  roomId: string;
  actorId: string;
  role: 'host' | 'editor' | 'viewer';
  snapshot: unknown;
  submit: (command: unknown) => Promise<unknown>;
  seek: (timeMs: number) => void;
}>;
