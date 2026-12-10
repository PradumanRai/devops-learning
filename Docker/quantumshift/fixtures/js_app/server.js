// Fixture app: deliberately uses quantum-vulnerable cryptography.
const crypto = require('crypto');
const jwt = require('jsonwebtoken');
const forge = require('node-forge');

const BITS = 2048;

function rsaKeys() {
  return crypto.generateKeyPairSync('rsa', { modulusLength: BITS });
}

function ecKeys() {
  return crypto.generateKeyPairSync('ec', { namedCurve: 'P-256' });
}

function dh() {
  return crypto.createDiffieHellman(2048);
}

function sign(payload, key) {
  return jwt.sign(payload, key, { algorithm: 'RS256' });
}

function verify(token, key) {
  return jwt.verify(token, key, { algorithms: ['ES256'] });
}

function legacyHash(s) {
  return crypto.createHash('sha1').update(s).digest('hex');
}

function forgeKeys() {
  return forge.pki.rsa.generateKeyPair({ bits: 4096 });
}

function fine(s) {
  return crypto.createHash('sha256').update(s).digest('hex');
}

module.exports = { rsaKeys, ecKeys, dh, sign, verify, legacyHash, forgeKeys, fine };
