import { generateKeyPairSync } from 'crypto';

export function makeKeys(): unknown {
  const size: number = 3072;
  return generateKeyPairSync('rsa', { modulusLength: size });
}
