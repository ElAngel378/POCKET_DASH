; PC Engine hardware, seen through the usual pages: $0000 I/O (bank $FF), $2000 RAM (bank $F8)
; the VDC sits in the first 256 bytes: write a:VDC_xx, or the assembler takes the zero page (RAM)
VDC_AR    = $0000
VDC_LO    = $0002
VDC_HI    = $0003
VCE_CTRL  = $0400
VCE_ADDR  = $0402
VCE_DATA  = $0404
PSG_SEL   = $0800
PSG_MAIN  = $0801
PSG_FINE  = $0802
PSG_ROUGH = $0803
PSG_CTRL  = $0804
PSG_PAN   = $0805
PSG_WAVE  = $0806
PSG_NOISE = $0807
PSG_LFOF  = $0808
PSG_LFOC  = $0809
TMR_LEN   = $0C00
TMR_ON    = $0C01
JOY       = $1000
IRQ_OFF   = $1402
IRQ_ACK   = $1403
