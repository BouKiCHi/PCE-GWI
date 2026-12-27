; Independent HuC6280 music player v0.06 PCM prototype.
; Bank 0 E000, music header E800. Event banks mapped at 4000..5fff.
; 8-byte event: duration lo,hi; period lo,hi; wave ID; volume; pan; noise.
; Zero duration = end/loop. Track/loop pointer: lo,hi,bank.
PSG_CH = $0800
PSG_MAIN = $0801
PSG_LO = $0802
PSG_HI = $0803
PSG_CTL = $0804
PSG_PAN = $0805
PSG_WAVE = $0806
PSG_NOISE = $0807
TIMER_LOAD = $0c00
TIMER_CTL = $0c01
IRQ_MASK = $1402
IRQ_ACK = $1403
PTR = $20
WAVE_PTR = $22
TRACK_LO = $2200
TRACK_HI = $2206
WAIT_LO = $220c
WAIT_HI = $2212
LOADED = $2218
DONE = $221e
TRACK_BANK = $2224
REP_COUNT = $222a
REP_LO = $2230
REP_HI = $2236
REP_BANK = $223c
TRACKS = $e800
LOOPS = $e812
WAVES = $e824
PCM_FLAG = $e7ff
PCM_ACTIVE = $2242
PCM_CHANNEL = $2243
PCM_LO = $2244
PCM_HI = $2245
PCM_BANK = $2246
PCM_LEN_LO = $2247
PCM_LEN_HI = $2248
PCM_DIV = $2249
PCM_PTR = $24

    .bank 0
    .org $e000
hes_init:
    sei
    csh
    cld
    jsr music_init
    cli
    rts

reset:
    sei
    csh
    cld
    ldx #$ff
    txs
    lda #$ff
    tam #0
    lda #$f8
    tam #1
    st0 #$05
    st1 #$00
    st2 #$00
    lda $0000
    jsr music_init
    cli
idle:
    bra idle

music_init:
    stz TIMER_CTL
    stz PCM_ACTIVE
    stz PCM_DIV
    lda #$07
    sta IRQ_MASK
    stz IRQ_ACK
    lda #$ff
    sta PSG_MAIN
    stz $0808
    stz $0809
    ldx #0
    ldy #0
init_track:
    txa
    sta PSG_CH
    stz PSG_CTL
    stz PSG_NOISE
    lda #$ff
    sta PSG_PAN
    stz WAIT_LO,x
    stz WAIT_HI,x
    stz DONE,x
    stz REP_COUNT,x
    lda #$ff
    sta LOADED,x
    lda TRACKS,y
    sta TRACK_LO,x
    iny
    lda TRACKS,y
    sta TRACK_HI,x
    iny
    lda TRACKS,y
    sta TRACK_BANK,x
    iny
    inx
    cpx #6
    bne init_track
    jsr tick
    lda PCM_FLAG
    cmp #1
    bne slow_timer
    jsr pcm_update
    lda #0
    bra timer_ready
slow_timer:
    lda #31
timer_ready:
    sta TIMER_LOAD
    stz IRQ_ACK
    lda #$03
    sta IRQ_MASK
    lda #1
    sta TIMER_CTL
    rts

irq_timer:
    pha
    phx
    phy
    ; Preserve MPR2 for callers when the driver is embedded in a game.
    tma #2
    pha
    stz IRQ_ACK
    lda PCM_FLAG
    cmp #1
    bne normal_music_irq
    tma #3
    pha
    inc PCM_DIV
    lda PCM_DIV
    cmp #32
    bne sample_irq
    stz PCM_DIV
    jsr tick
sample_irq:
    jsr pcm_update
    pla
    tam #3
    bra irq_done
normal_music_irq:
    jsr tick
irq_done:
    pla
    tam #2
    ply
    plx
    pla
    rti
irq_unused:
    rti

tick:
    ldx #0
tick_track:
    lda DONE,x
    bne tick_next
    lda WAIT_LO,x
    ora WAIT_HI,x
    beq tick_fetch
    lda WAIT_LO,x
    bne dec_low
    dec WAIT_HI,x
dec_low:
    dec WAIT_LO,x
    lda WAIT_LO,x
    ora WAIT_HI,x
    bne tick_next
tick_fetch:
    jsr next_event
tick_next:
    inx
    cpx #6
    bne tick_track
    rts

next_event:
    lda TRACK_LO,x
    sta <PTR
    lda TRACK_HI,x
    sta <PTR+1
map_track:
    lda TRACK_BANK,x
    tam #2
read_duration:
    ldy #0
    lda [PTR],y
    sta WAIT_LO,x
    iny
    lda [PTR],y
    sta WAIT_HI,x
    ora WAIT_LO,x
    beq read_command
    jmp event_ready
read_command:
    ldy #2
    lda [PTR],y
    beq track_end
    cmp #1
    beq repeat_start
    cmp #2
    beq repeat_end
    cmp #3
    beq repeat_escape
    ; Unknown opcode is treated as a safe track stop.
    jmp finished
repeat_start:
    iny
    lda [PTR],y
    sta REP_COUNT,x
    jsr advance_ptr
    lda TRACK_LO,x
    sta REP_LO,x
    lda TRACK_HI,x
    sta REP_HI,x
    lda TRACK_BANK,x
    sta REP_BANK,x
    jmp next_event
repeat_end:
    lda REP_COUNT,x
    cmp #2
    bcc repeat_done
    dec REP_COUNT,x
    lda REP_LO,x
    sta TRACK_LO,x
    lda REP_HI,x
    sta TRACK_HI,x
    lda REP_BANK,x
    sta TRACK_BANK,x
    jmp next_event
repeat_done:
    stz REP_COUNT,x
    jsr advance_ptr
    jmp next_event
repeat_escape:
    lda REP_COUNT,x
    cmp #1
    bne repeat_skip_escape
    stz REP_COUNT,x
    ldy #3
    lda [PTR],y
    sta TRACK_LO,x
    iny
    lda [PTR],y
    sta TRACK_HI,x
    iny
    lda [PTR],y
    sta TRACK_BANK,x
    jmp next_event
repeat_skip_escape:
    jsr advance_ptr
    jmp next_event
track_end:
    jsr stop_pcm_channel
    txa
    sta PSG_CH
    stz PSG_CTL
    stz PSG_NOISE
    ; loop pointer = 3*channel
    txa
    asl a
    stx <WAVE_PTR
    clc
    adc <WAVE_PTR
    tay
    lda LOOPS,y
    sta <PTR
    iny
    lda LOOPS,y
    sta <PTR+1
    iny
    lda LOOPS,y
    beq finished
    sta TRACK_BANK,x
    stz REP_COUNT,x
    jmp map_track
finished:
    lda #1
    sta DONE,x
    rts
event_ready:
    jsr stop_pcm_channel
    txa
    sta PSG_CH
    ldy #7
    lda [PTR],y
    sta PSG_NOISE
    ldy #5
    lda [PTR],y
    bne event_check_mode
    jmp event_rest
event_check_mode:
    bpl wave_event
    jmp start_pcm
wave_event:
    dey
    lda [PTR],y
    cmp LOADED,x
    beq waveform_ready
    sta LOADED,x
    asl a
    tay
    lda #0
    adc #0
    beq wave_low
    lda WAVES+$100,y
    sta <WAVE_PTR
    lda WAVES+$101,y
    bra wave_pointer_done
wave_low:
    lda WAVES,y
    sta <WAVE_PTR
    lda WAVES+1,y
wave_pointer_done:
    sta <WAVE_PTR+1
    lda #$40
    sta PSG_CTL
    stz PSG_CTL
    ldy #0
copy_wave:
    lda [WAVE_PTR],y
    sta PSG_WAVE
    iny
    cpy #32
    bne copy_wave
waveform_ready:
    ldy #2
    lda [PTR],y
    sta PSG_LO
    iny
    lda [PTR],y
    sta PSG_HI
    ldy #6
    lda [PTR],y
    sta PSG_PAN
    dey
    lda [PTR],y
    ora #$80
    sta PSG_CTL
    bra advance
event_rest:
    stz PSG_CTL
advance:
    jsr advance_ptr
    rts
advance_ptr:
    clc
    lda <PTR
    adc #8
    sta TRACK_LO,x
    lda <PTR+1
    adc #0
    cmp #$60
    bne store_hi
    lda #$40
    inc TRACK_BANK,x
store_hi:
    sta TRACK_HI,x
    rts

stop_pcm_channel:
    lda PCM_ACTIVE
    beq stop_pcm_return
    cpx PCM_CHANNEL
    bne stop_pcm_return
    stz PCM_ACTIVE
    txa
    sta PSG_CH
    stz PSG_CTL
stop_pcm_return:
    rts

start_pcm:
    ; event: duration, sample length, descriptor ID, bit7|volume, pan.
    ldy #2
    lda [PTR],y
    sta PCM_LEN_LO
    iny
    lda [PTR],y
    sta PCM_LEN_HI
    iny
    lda [PTR],y
    asl a
    tay
    lda #0
    adc #0
    beq pcm_desc_low
    lda WAVES+$100,y
    sta <WAVE_PTR
    lda WAVES+$101,y
    bra pcm_desc_ready
pcm_desc_low:
    lda WAVES,y
    sta <WAVE_PTR
    lda WAVES+1,y
pcm_desc_ready:
    sta <WAVE_PTR+1
    ldy #0
    lda [WAVE_PTR],y
    sta PCM_LO
    iny
    lda [WAVE_PTR],y
    sta PCM_HI
    iny
    lda [WAVE_PTR],y
    sta PCM_BANK
    stx PCM_CHANNEL
    lda #$ff
    sta LOADED,x
    ldy #6
    lda [PTR],y
    sta PSG_PAN
    dey
    lda [PTR],y
    and #$1f
    ora #$c0
    sta PSG_CTL
    lda #1
    sta PCM_ACTIVE
    jmp advance

pcm_update:
    lda PCM_ACTIVE
    beq pcm_return
    lda PCM_LEN_LO
    ora PCM_LEN_HI
    bne pcm_read
    lda PCM_CHANNEL
    sta PSG_CH
    stz PSG_CTL
    stz PCM_ACTIVE
    rts
pcm_read:
    lda PCM_BANK
    tam #3
    lda PCM_LO
    sta <PCM_PTR
    lda PCM_HI
    sta <PCM_PTR+1
    lda PCM_CHANNEL
    sta PSG_CH
    ldy #0
    lda [PCM_PTR],y
    sta PSG_WAVE
    inc PCM_LO
    bne pcm_decrement
    inc PCM_HI
    lda PCM_HI
    cmp #$80
    bne pcm_decrement
    lda #$60
    sta PCM_HI
    inc PCM_BANK
pcm_decrement:
    lda PCM_LEN_LO
    bne pcm_dec_low
    dec PCM_LEN_HI
pcm_dec_low:
    dec PCM_LEN_LO
pcm_return:
    rts

    .org $fff6
    .dw irq_unused,irq_unused,irq_timer,irq_unused,reset
