; The WHDLoad slave (wrapper) of a WHDLoad archive: it starts Kickstart 3.1 with the drawer "data" as the disk.
; Made from the public domain example kick31.asm of the WHDLoad developer package, by Wepl. whdload.py puts the
; name of the program and the memory in it. To build it, with that package, the includes of the NDK 3.2 and vasm:
;   vasmm68k_mot -Fhunkexe -kick1hunks -nosym -I lvos -I Include -I Src/sources -I NDK/Include_I -o whdload.slave whdload.s
; The drawer lvos needs lvo/dos.i, exec.i, graphics.i and so on: files with only  INCLUDE lvo/dos_lib.i  of the NDK.

	INCLUDE	whdload.i
	INCLUDE	whdmacros.i

CHIPMEMSIZE	= $123000	; whdload.py puts the real sizes in
FASTMEMSIZE	= $145000
NUMDRIVES	= 0
WPDRIVES	= %0000
BLACKSCREEN
CACHECHIP
FONTHEIGHT	= 8
HDINIT
IOCACHE		= 4096
NO68020
POINTERTICKS	= 1
SETKEYBOARD
WHDCTRL

slv_Version	= 17
slv_Flags	= WHDLF_NoError
slv_keyexit	= $59		; F10

	INCLUDE	whdload/kick31.s

slv_CurrentDir	dc.b	"data",0
slv_name	dcb.b	32,"N"		; whdload.py fills in these three, with a 0 behind the text
		dc.b	0
slv_copy	dcb.b	64,"C"
		dc.b	0
slv_info	dcb.b	64,"I"
		dc.b	0
slv_config	= slv_base
	EVEN
	END
