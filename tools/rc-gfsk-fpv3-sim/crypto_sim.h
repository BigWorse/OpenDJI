/* crypto_sim.h - AES-128 (software) + software CCM for the standalone fpv3 sim */
#ifndef CRYPTO_SIM_H
#define CRYPTO_SIM_H
#include <stdint.h>

typedef struct { uint8_t rk[176]; } aes128_ctx_t;

void crypto_init(void);
void aes128_set_key(aes128_ctx_t *ctx, const uint8_t key[16]);
void aes128_encrypt_block(const aes128_ctx_t *ctx, const uint8_t in[16], uint8_t out[16]);
void aes128_decrypt_block(const aes128_ctx_t *ctx, const uint8_t in[16], uint8_t out[16]);

void sim_ccm_encrypt(const uint8_t key[16], const uint8_t iv[8],
                     const uint8_t *msg, uint16_t len, uint8_t *ct, uint8_t tag[4]);
void sim_ccm_decrypt_pt(const uint8_t key[16], const uint8_t iv[8],
                        const uint8_t *ct, uint16_t len, uint8_t *pt);
#endif
