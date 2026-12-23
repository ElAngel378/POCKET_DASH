;;; The sound processor's commands (nullsound is ngdevkit's driver): a song is one long recording (ADPCM-B), the
;;; game's recordings and the crash are short ones (ADPCM-A). neogeo/tools/music.py makes them and gen/samples.inc
        .include "helpers.inc"
        .include "ym2610.inc"
        .include "samples.inc"
        .area   CODE

cmd_jmptable::
        jp      snd_command_unused
        jp      snd_command_01_prepare_for_rom_switch
        jp      snd_command_unused
        jp      snd_command_03_reset_driver
        jp      song_stop
        jp      crash
        jp      complete
        jp      quit
        jp      play
        jp      song_hold
        jp      song_go_20
        jp      song_go_12
        .rept   4
        jp      snd_command_unused
        .endm
        song_commands
        init_unused_cmd_jmptable

;;; a song waits: no step from sample to sample
song_hold:
        ld      hl, #0
        jr      song_step
song_go_20:
        ld      hl, #STEP_20
        jr      song_step
song_go_12:
        ld      hl, #STEP_12
song_step:
        ld      b, #REG_ADPCM_B_DELTA_N_LSB
        ld      c, l
        call    ym2610_write_port_a
        ld      b, #REG_ADPCM_B_DELTA_N_MSB
        ld      c, h
        call    ym2610_write_port_a
        ret

song_stop:
        jp      snd_adpcm_b_stop
crash:
        ld      ix, #sample_crash
        jp      snd_adpcm_a_play
complete:
        ld      ix, #sample_complete
        jp      snd_adpcm_a_play
quit:
        ld      ix, #sample_quit
        jp      snd_adpcm_a_play
play:
        ld      ix, #sample_play
        jp      snd_adpcm_a_play
        song_functions
        sample_tables
