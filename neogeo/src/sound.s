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
        .rept   7
        jp      snd_command_unused
        .endm
        song_commands
        init_unused_cmd_jmptable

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
