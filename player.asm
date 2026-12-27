; PCE-only display bank. The independent HES/music template remains driver.pce.
; The compiler copies the boot/IRQ stubs into the unused E700 region, appends
; the UI bank, and sets E7FE plus IRQ1/reset vectors. MPR4 stays private to UI.
    .include "driver.asm"

PLAYER_BANK = $e7fe
TEXT_PTR = $28
FRAMES = $2250
DIGITS = $2251 ; minute tens, minutes, colon (10), second tens, seconds
PLAYER_STATE = $2256 ; 0=ready, 1=playing, 2=paused, 3=finished
CLOCK_ROW = $2257
FRAME_PENDING = $2258
JOY_PREV = $2259
JOY_PORT = $1000
VDC_DATA = $0002
VDC_HIGH = $0003

    .bank 0
    .org $e700
player_reset:
    sei
    csh
    cld
    ldx #$ff
    txs
    lda #$ff
    tam #0
    lda #$f8
    tam #1
    lda PLAYER_BANK
    tam #4
    jmp player_main

    .org $e720
player_vblank_irq:
    pha
    lda $0000
    and #$20
    beq vblank_done
    inc FRAME_PENDING
vblank_done:
    pla
    rti

    .bank 1
    .org $8000
player_main:
    stz TIMER_CTL
    stz PSG_MAIN
    lda #$07
    sta IRQ_MASK
    stz PLAYER_STATE
    stz FRAME_PENDING
    stz JOY_PREV
    jsr reset_clock
    jsr video_init
    jsr draw_static
    jsr draw_clock
    st0 #$05
    st1 #$88 ; BG enabled, VBlank IRQ enabled.
    st2 #$00
    jsr wait_vblank
    lda #$05 ; IRQ2 and timer masked, VDC enabled.
    sta IRQ_MASK
    cli
    lda player_autostart
    beq player_loop
    jsr start_music

player_loop:
    lda FRAME_PENDING
    beq player_loop
    dec FRAME_PENDING
    jsr read_buttons
    cmp #$04
    beq restart_pressed
    cmp #$08
    beq run_pressed
    lda PLAYER_STATE
    cmp #1
    bne player_loop
    ; Count visible frames at approximately 60 Hz, only while playing.
    inc FRAMES
    lda FRAMES
    cmp #60
    bcc check_end
    stz FRAMES
    jsr clock_second
    jsr draw_clock
check_end:
    lda DONE
    and DONE+1
    and DONE+2
    and DONE+3
    and DONE+4
    and DONE+5
    beq player_loop
    jsr stop_music_timer
    lda #3
    sta PLAYER_STATE
    jsr draw_status
    bra player_loop

restart_pressed:
    jsr start_music
    bra player_loop
run_pressed:
    lda PLAYER_STATE
    cmp #1
    beq pause_pressed
    cmp #2
    beq resume_pressed
    jsr start_music
    bra player_loop
pause_pressed:
    jsr stop_music_timer
    lda #2
    sta PLAYER_STATE
    jsr draw_status
    bra player_loop
resume_pressed:
    ; Preserve track pointers, PSG oscillator state, PCM position/divider,
    ; and elapsed frames. Restart the hardware timer at its loaded period.
    sei
    stz IRQ_ACK
    lda #$ff
    sta PSG_MAIN
    lda #1
    sta PLAYER_STATE
    sta IRQ_MASK
    sta TIMER_CTL
    cli
    jsr draw_status
    jmp player_loop

start_music:
    ; Reinitialize all tracks and the PCM engine, exactly as on a fresh boot.
    sei
    stz TIMER_CTL
    stz PSG_MAIN
    jsr music_init
    lda #$01
    sta IRQ_MASK
    sta PLAYER_STATE
    cli
    jsr reset_clock
    jsr draw_clock
    jmp draw_status

stop_music_timer:
    sei
    stz TIMER_CTL
    lda #$05
    sta IRQ_MASK
    stz IRQ_ACK
    stz PSG_MAIN
    cli
    rts

reset_clock:
    stz FRAMES
    stz DIGITS
    stz DIGITS+1
    lda #10
    sta DIGITS+2
    stz DIGITS+3
    stz DIGITS+4
    rts

; Reset the controller select/clear sequence (also selects port 1 on a tap),
; then read the active-low button nibble. Return only new SELECT/RUN presses.
read_buttons:
    lda #$01
    sta JOY_PORT
    lda #$03
    sta JOY_PORT
    lda #$01
    sta JOY_PORT
    nop
    nop
    stz JOY_PORT
    nop
    nop
    lda JOY_PORT
    eor #$ff
    and #$0c
    tax
    eor JOY_PREV
    stx JOY_PREV
    and JOY_PREV
    rts

wait_vblank:
    lda $0000
    and #$20
    beq wait_vblank
    rts

clock_second:
    lda DIGITS
    cmp #9
    bne clock_inc
    lda DIGITS+1
    cmp #9
    bne clock_inc
    lda DIGITS+3
    cmp #5
    bne clock_inc
    lda DIGITS+4
    cmp #9
    beq clock_return
clock_inc:
    inc DIGITS+4
    lda DIGITS+4
    cmp #10
    bcc clock_return
    stz DIGITS+4
    inc DIGITS+3
    lda DIGITS+3
    cmp #6
    bcc clock_return
    stz DIGITS+3
    inc DIGITS+1
    lda DIGITS+1
    cmp #10
    bcc clock_return
    stz DIGITS+1
    inc DIGITS
clock_return:
    rts

video_init:
    ; 256x224, 32x32 BAT, 8x8 tiles. Disable rendering during VRAM writes.
    stz $0400
    st0 #$05
    st1 #$00
    st2 #$00
    st0 #$07
    st1 #$00
    st2 #$00
    st0 #$08
    st1 #$00
    st2 #$00
    st0 #$09
    st1 #$00
    st2 #$00
    st0 #$0a
    st1 #$02
    st2 #$02
    st0 #$0b
    st1 #$1f
    st2 #$04
    st0 #$0c
    st1 #$02
    st2 #$0f
    st0 #$0d
    st1 #$df
    st2 #$00
    st0 #$0e
    st1 #$0c
    st2 #$00
    ; Background and white normal font, teal clock in palette 1.
    stz $0402
    stz $0403
    lda #$01
    sta $0404
    stz $0405
    lda #$ff
    sta $0404
    lda #$01
    sta $0405
    lda #$11
    sta $0402
    stz $0403
    lda #$d7
    sta $0404
    lda #$01
    sta $0405
    ; The border outside the active VDC display uses VCE color $100,
    ; not BG color $000. Match it to the initialized dark-blue background.
    stz $0402
    lda #$01
    sta $0403
    sta $0404
    stz $0405
    ; Fill all 1024 BAT cells with the blank tile (#$100).
    lda #0
    tax
    jsr cursor
    ldx #4
    ldy #0
clear_bat:
    stz VDC_DATA
    lda #1
    sta VDC_HIGH
    iny
    bne clear_bat
    dex
    bne clear_bat
    ; Tile index $100 means VRAM word address $1000. 140 tiles.
    lda #0
    ldx #$10
    jsr cursor
    tia font_data,VDC_DATA,font_end-font_data
    rts

; A/X = low/high BAT or VRAM word address.
cursor:
    st0 #$00
    sta VDC_DATA
    stx VDC_HIGH
    st0 #$02
    rts

; A/X = text pointer. ASCII $20..$7f indexes tile $100..$15f.
text:
    sta <TEXT_PTR
    stx <TEXT_PTR+1
    ldy #0
text_next:
    lda [TEXT_PTR],y
    beq text_done
    sec
    sbc #$20
    sta VDC_DATA
    lda #1
    sta VDC_HIGH
    iny
    bne text_next
text_done:
    rts

draw_static:
    lda #LOW(3*32+9)
    ldx #HIGH(3*32+9)
    jsr cursor
    lda #LOW(header_text)
    ldx #HIGH(header_text)
    jsr text
    lda #LOW(5*32+2)
    ldx #HIGH(5*32+2)
    jsr cursor
    lda #LOW(rule_text)
    ldx #HIGH(rule_text)
    jsr text
    lda #LOW(8*32+2)
    ldx #HIGH(8*32+2)
    jsr cursor
    lda #LOW(title_label)
    ldx #HIGH(title_label)
    jsr text
    lda #LOW(10*32+2)
    ldx #HIGH(10*32+2)
    jsr cursor
    lda #LOW(player_title)
    ldx #HIGH(player_title)
    jsr text
    lda #LOW(14*32+12)
    ldx #HIGH(14*32+12)
    jsr cursor
    lda #LOW(elapsed_text)
    ldx #HIGH(elapsed_text)
    jsr text
    jsr draw_status
    lda #LOW(23*32+2)
    ldx #HIGH(23*32+2)
    jsr cursor
    lda #LOW(rule_text)
    ldx #HIGH(rule_text)
    jsr text
    lda #LOW(25*32+8)
    ldx #HIGH(25*32+8)
    jsr cursor
    lda #LOW(run_text)
    ldx #HIGH(run_text)
    jsr text
    lda #LOW(26*32+8)
    ldx #HIGH(26*32+8)
    jsr cursor
    lda #LOW(select_text)
    ldx #HIGH(select_text)
    jmp text

draw_status:
    lda #LOW(20*32+11)
    ldx #HIGH(20*32+11)
    jsr cursor
    lda PLAYER_STATE
    asl a
    tax
    lda status_ptrs,x
    pha
    lda status_ptrs+1,x
    tax
    pla
    jmp text

; 16x16 digits are stored as four tiles, row-major, starting at $160.
draw_clock:
    stz CLOCK_ROW
    lda #LOW(16*32+11)
    ldx #HIGH(16*32+11)
    jsr cursor
    jsr clock_tiles
    lda #2
    sta CLOCK_ROW
    lda #LOW(17*32+11)
    ldx #HIGH(17*32+11)
    jsr cursor
clock_tiles:
    ldy #0
digit_tile:
    lda DIGITS,y
    asl a
    asl a
    clc
    adc #$60
    adc CLOCK_ROW
    sta VDC_DATA
    pha
    lda #$11
    sta VDC_HIGH
    pla
    inc a
    sta VDC_DATA
    lda #$11
    sta VDC_HIGH
    iny
    cpy #5
    bne digit_tile
    rts

header_text: .db "PCE-GWI PLAYER",0
rule_text: .db "----------------------------",0
title_label: .db "TITLE",0
elapsed_text: .db "ELAPSED",0
status_ptrs: .dw ready_text,playing_text,paused_text,finished_text
ready_text: .db "PRESS RUN ",0
playing_text: .db " PLAYING  ",0
paused_text: .db " PAUSED   ",0
finished_text: .db " FINISHED ",0
run_text: .db "RUN: PLAY/PAUSE",0
select_text: .db "SELECT: RESTART",0
    .include "player_font.inc"
    .org $9fc0
player_title:
    .db "UNTITLED",0
    .org $9fe0
player_autostart:
    .db 0
