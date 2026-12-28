/* startup.c -- Cortex-M4 vector table + reset handler for the nRF52840.
 *
 * Freestanding: no CMSIS, no SDK.  Copy .data, zero .bss, run main().
 * A HardFault handler that spins on a distinctive LED pattern makes bring-up
 * failures obvious instead of silent.
 */
#include <stdint.h>
#include "nrf52840.h"
#include "board.h"

extern uint32_t _sidata, _sdata, _edata, _sbss, _ebss, _estack;
extern int main(void);

void Reset_Handler(void);
void Default_Handler(void);

/* Weak aliases: every vector that we do not implement falls back to a spin. */
#define WEAK_ALIAS __attribute__((weak, alias("Default_Handler")))

void NMI_Handler(void)        WEAK_ALIAS;
void HardFault_Handler(void)  WEAK_ALIAS;
void MemManage_Handler(void)  WEAK_ALIAS;
void BusFault_Handler(void)   WEAK_ALIAS;
void UsageFault_Handler(void) WEAK_ALIAS;
void SVC_Handler(void)        WEAK_ALIAS;
void DebugMon_Handler(void)   WEAK_ALIAS;
void PendSV_Handler(void)     WEAK_ALIAS;
void SysTick_Handler(void)    WEAK_ALIAS;
void POWER_CLOCK_IRQHandler(void)  WEAK_ALIAS;
void RADIO_IRQHandler(void)        WEAK_ALIAS;
void UARTE0_UART0_IRQHandler(void) WEAK_ALIAS;
void SPIM0_SPIS0_TWIM0_TWIS0_SPI0_TWI0_IRQHandler(void) WEAK_ALIAS;
void SPIM1_SPIS1_TWIM1_TWIS1_SPI1_TWI1_IRQHandler(void) WEAK_ALIAS;
void NFCT_IRQHandler(void)         WEAK_ALIAS;
void GPIOTE_IRQHandler(void)       WEAK_ALIAS;
void SAADC_IRQHandler(void)        WEAK_ALIAS;
void TIMER0_IRQHandler(void)       WEAK_ALIAS;
void TIMER1_IRQHandler(void)       WEAK_ALIAS;
void TIMER2_IRQHandler(void)       WEAK_ALIAS;
void RTC0_IRQHandler(void)         WEAK_ALIAS;
void TEMP_IRQHandler(void)         WEAK_ALIAS;
void RNG_IRQHandler(void)          WEAK_ALIAS;
void ECB_IRQHandler(void)          WEAK_ALIAS;
void CCM_IRQHandler(void)          WEAK_ALIAS;
void AAR_IRQHandler(void)          WEAK_ALIAS;
void WDT_IRQHandler(void)          WEAK_ALIAS;
void RTC1_IRQHandler(void)         WEAK_ALIAS;
void QDEC_IRQHandler(void)         WEAK_ALIAS;
void COMP_LPCOMP_IRQHandler(void)  WEAK_ALIAS;
void SWI0_EGU0_IRQHandler(void)    WEAK_ALIAS;
void SWI1_EGU1_IRQHandler(void)    WEAK_ALIAS;
void SWI2_EGU2_IRQHandler(void)    WEAK_ALIAS;
void SWI3_EGU3_IRQHandler(void)    WEAK_ALIAS;
void SWI4_EGU4_IRQHandler(void)    WEAK_ALIAS;
void SWI5_EGU5_IRQHandler(void)    WEAK_ALIAS;
void TIMER3_IRQHandler(void)       WEAK_ALIAS;
void TIMER4_IRQHandler(void)       WEAK_ALIAS;
void PWM0_IRQHandler(void)         WEAK_ALIAS;
void PWM1_IRQHandler(void)         WEAK_ALIAS;
void PWM2_IRQHandler(void)         WEAK_ALIAS;
void SPIM2_SPIS2_SPI2_IRQHandler(void) WEAK_ALIAS;
void RTC2_IRQHandler(void)         WEAK_ALIAS;
void I2S_IRQHandler(void)          WEAK_ALIAS;
void FPU_IRQHandler(void)          WEAK_ALIAS;
void USBD_IRQHandler(void)         WEAK_ALIAS;
void UARTE1_IRQHandler(void)       WEAK_ALIAS;
void QSPI_IRQHandler(void)         WEAK_ALIAS;
void CRYPTOCELL_IRQHandler(void)   WEAK_ALIAS;
void CCM_AAR_IRQHandler(void)         WEAK_ALIAS;
void PDM_IRQHandler(void)         WEAK_ALIAS;
void MWU_IRQHandler(void)         WEAK_ALIAS;
void PWM3_IRQHandler(void)         WEAK_ALIAS;
void SPIM3_IRQHandler(void)         WEAK_ALIAS;

/* The two handlers we really implement are declared by their own files. */

__attribute__((section(".isr_vector"), used))
void (*const g_vectors[])(void) = {
    (void (*)(void))(&_estack),      /* initial stack pointer */
    Reset_Handler,
    NMI_Handler,
    HardFault_Handler,
    MemManage_Handler,
    BusFault_Handler,
    UsageFault_Handler,
    0, 0, 0, 0,
    SVC_Handler,
    DebugMon_Handler,
    0,
    PendSV_Handler,
    SysTick_Handler,
    /* external interrupts 0..47 (nRF52840) */
    POWER_CLOCK_IRQHandler,
    RADIO_IRQHandler,
    UARTE0_UART0_IRQHandler,
    SPIM0_SPIS0_TWIM0_TWIS0_SPI0_TWI0_IRQHandler,
    SPIM1_SPIS1_TWIM1_TWIS1_SPI1_TWI1_IRQHandler,
    NFCT_IRQHandler,
    GPIOTE_IRQHandler,
    SAADC_IRQHandler,
    TIMER0_IRQHandler,
    TIMER1_IRQHandler,
    TIMER2_IRQHandler,
    RTC0_IRQHandler,
    TEMP_IRQHandler,
    RNG_IRQHandler,
    ECB_IRQHandler,
    CCM_AAR_IRQHandler,
    WDT_IRQHandler,
    RTC1_IRQHandler,
    QDEC_IRQHandler,
    COMP_LPCOMP_IRQHandler,
    SWI0_EGU0_IRQHandler,
    SWI1_EGU1_IRQHandler,
    SWI2_EGU2_IRQHandler,
    SWI3_EGU3_IRQHandler,
    SWI4_EGU4_IRQHandler,
    SWI5_EGU5_IRQHandler,
    TIMER3_IRQHandler,
    TIMER4_IRQHandler,
    PWM0_IRQHandler,
    PDM_IRQHandler,
    0,
    0,
    MWU_IRQHandler,
    PWM1_IRQHandler,
    PWM2_IRQHandler,
    SPIM2_SPIS2_SPI2_IRQHandler,
    RTC2_IRQHandler,
    I2S_IRQHandler,
    FPU_IRQHandler,
    USBD_IRQHandler,
    UARTE1_IRQHandler,
    QSPI_IRQHandler,
    CRYPTOCELL_IRQHandler,
    0,
    0,
    PWM3_IRQHandler,
    0,
    SPIM3_IRQHandler,
};

void Default_Handler(void)
{
    /* Blink LED1 forever: distinguishes "stuck in an unexpected IRQ" from a
     * silent hang. */
    for (;;) {
        GPIO_OUTCLR = 1u << BOARD_LED_PAIR;
        for (volatile uint32_t i = 0; i < 200000u; i++) {
        }
        GPIO_OUTSET = 1u << BOARD_LED_PAIR;
        for (volatile uint32_t i = 0; i < 200000u; i++) {
        }
    }
}

void Reset_Handler(void)
{
    /* copy .data from flash to RAM */
    uint32_t *src = &_sidata;
    for (uint32_t *dst = &_sdata; dst < &_edata;) {
        *dst++ = *src++;
    }
    /* zero .bss */
    for (uint32_t *dst = &_sbss; dst < &_ebss;) {
        *dst++ = 0;
    }

    /* LEDs off early so a hang is visible */
    GPIO_OUTSET = (1u << BOARD_LED_RX) | (1u << BOARD_LED_PAIR) | (1u << BOARD_LED_SCAN);
    GPIO_PIN_CNF(BOARD_LED_RX) = 3u;
    GPIO_PIN_CNF(BOARD_LED_PAIR) = 3u;
    GPIO_PIN_CNF(BOARD_LED_SCAN) = 3u;
    GPIO_DIRSET = (1u << BOARD_LED_RX) | (1u << BOARD_LED_PAIR) | (1u << BOARD_LED_SCAN);

    /* the UF2 bootloader / SoftDevice may have left interrupts enabled or
     * pending; clear all of them before the sniffer starts its own */
    {
        volatile uint32_t *icer = (volatile uint32_t *)0xE000E180UL;
        volatile uint32_t *icpr = (volatile uint32_t *)0xE000E280UL;
        for (uint32_t i = 0; i < 8u; i++) {
            icer[i] = 0xFFFFFFFFu;
            icpr[i] = 0xFFFFFFFFu;
        }
    }

    SCB_VTOR = (uint32_t)(uintptr_t)g_vectors;
    (void)main();
    for (;;) {
    }
}
