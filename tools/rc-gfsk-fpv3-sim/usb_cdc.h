/* usb_cdc.h -- on-chip USB CDC-ACM virtual COM port for the XIAO nRF52840.
 *
 * The same byte stream that hw_uart_write() sends on the TTL UART can also
 * be read from a host "COMx" port when the XIAO is plugged in via its USB-C
 * connector (nRF52840 USBD, full speed 12 Mbps, on-chip PHY).
 */
#ifndef USB_CDC_H
#define USB_CDC_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Reset internal state. Call once at init (after clocks are running). */
void usb_cdc_init(void);

/* Service the USB state machine + bulk IN/OUT. Call from the main loop. */
void usb_cdc_poll(void);

/* Queue bytes for the USB CDC IN channel (never blocks; drops if ring full). */
void usb_cdc_write(const uint8_t *data, uint32_t len);

/* -1 if no command byte available from the host. */
int  usb_cdc_read_byte(void);

/* True once the host has configured the CDC interface (data can flow). */
int  usb_cdc_configured(void);

#ifdef __cplusplus
}
#endif

#endif /* USB_CDC_H */
