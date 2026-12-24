#pragma once
/* Host fake for the pinned-OTA manifest hash (ota.c): a real SHA-256
 * (FIPS 180-4), not a stub that "verifies" -- the harness asserts the
 * known "abc" vector before trusting it, and a pinned download can
 * then be exercised past the manifest check to the boot switch
 * (independent review 2026-12-11 #4). Only the hash calls ota.c makes. */
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef int psa_status_t;
#define PSA_SUCCESS 0
#define PSA_ALG_SHA_256 0x02000009
typedef struct {
    uint32_t h[8];
    uint64_t bytes;
    uint8_t block[64];
    size_t used;
    int live;
} psa_hash_operation_t;
#define PSA_HASH_OPERATION_INIT { {0}, 0, {0}, 0, 0 }
static inline psa_status_t psa_crypto_init(void) { return PSA_SUCCESS; }
static inline uint32_t psa_fake_rotr(uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }
static inline void psa_fake_compress(psa_hash_operation_t *op, const uint8_t *p)
{
    static const uint32_t k[64] = {
        0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
        0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
        0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
        0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
        0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
        0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
        0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
        0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2 };
    uint32_t w[64], a, b, c, d, e, f, g, h;
    for (int i = 0; i < 16; i++)
        w[i] = ((uint32_t)p[4*i] << 24) | ((uint32_t)p[4*i+1] << 16)
             | ((uint32_t)p[4*i+2] << 8) | p[4*i+3];
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = psa_fake_rotr(w[i-15],7) ^ psa_fake_rotr(w[i-15],18) ^ (w[i-15] >> 3);
        uint32_t s1 = psa_fake_rotr(w[i-2],17) ^ psa_fake_rotr(w[i-2],19) ^ (w[i-2] >> 10);
        w[i] = w[i-16] + s0 + w[i-7] + s1;
    }
    a=op->h[0]; b=op->h[1]; c=op->h[2]; d=op->h[3];
    e=op->h[4]; f=op->h[5]; g=op->h[6]; h=op->h[7];
    for (int i = 0; i < 64; i++) {
        uint32_t s1 = psa_fake_rotr(e,6) ^ psa_fake_rotr(e,11) ^ psa_fake_rotr(e,25);
        uint32_t t1 = h + s1 + ((e & f) ^ (~e & g)) + k[i] + w[i];
        uint32_t s0 = psa_fake_rotr(a,2) ^ psa_fake_rotr(a,13) ^ psa_fake_rotr(a,22);
        uint32_t t2 = s0 + ((a & b) ^ (a & c) ^ (b & c));
        h=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
    }
    op->h[0]+=a; op->h[1]+=b; op->h[2]+=c; op->h[3]+=d;
    op->h[4]+=e; op->h[5]+=f; op->h[6]+=g; op->h[7]+=h;
}
static inline psa_status_t psa_hash_setup(psa_hash_operation_t *op, int alg)
{
    if (alg != PSA_ALG_SHA_256) return -1;
    static const uint32_t init[8] = { 0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                                      0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19 };
    memset(op, 0, sizeof(*op));
    memcpy(op->h, init, sizeof(init));
    op->live = 1;
    return PSA_SUCCESS;
}
static inline psa_status_t psa_hash_update(psa_hash_operation_t *op, const uint8_t *in, size_t n)
{
    if (!op->live) return -1;
    op->bytes += n;
    while (n) {
        size_t take = 64 - op->used < n ? 64 - op->used : n;
        memcpy(op->block + op->used, in, take);
        op->used += take; in += take; n -= take;
        if (op->used == 64) { psa_fake_compress(op, op->block); op->used = 0; }
    }
    return PSA_SUCCESS;
}
static inline psa_status_t psa_hash_finish(psa_hash_operation_t *op, uint8_t *out, size_t cap, size_t *n)
{
    if (!op->live || cap < 32) { *n = 0; return -1; }
    uint64_t bits = op->bytes * 8;
    uint8_t pad = 0x80;
    psa_hash_update(op, &pad, 1);
    uint8_t zero = 0;
    while (op->used != 56) psa_hash_update(op, &zero, 1);
    uint8_t len[8];
    for (int i = 0; i < 8; i++) len[i] = (uint8_t)(bits >> (56 - 8*i));
    psa_hash_update(op, len, 8);
    for (int i = 0; i < 8; i++)
        for (int j = 0; j < 4; j++) out[4*i+j] = (uint8_t)(op->h[i] >> (24 - 8*j));
    *n = 32;
    op->live = 0;
    return PSA_SUCCESS;
}
static inline psa_status_t psa_hash_abort(psa_hash_operation_t *op)
{ op->live = 0; return PSA_SUCCESS; }
