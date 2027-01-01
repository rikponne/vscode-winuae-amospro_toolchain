| uaecmd: a small Amiga command. It gives its arguments to WinUAE, such as "KEY_F5 1",
| and then waits 1/25 second. The scripts put it on the drive Tool: (UAECMD in winuae.py).
| Made with: m68k-linux-gnu-as -m68000 uaecmd.s, then ld -Ttext 0 --oformat binary.
	movem.l	%d2-%d7/%a2-%a6,-(%sp)
	move.l	%a0,%a2			| the arguments
	move.l	%d0,%d2			| and their length
	lea	-512(%sp),%sp
	move.l	%sp,%a3			| room for the answer
	clr.b	-1(%a2,%d2.l)		| no line end
	move.l	#512,-(%sp)
	move.l	%a3,-(%sp)
	move.l	%d2,-(%sp)
	move.l	%a2,-(%sp)
	move.l	#-1,-(%sp)
	move.l	#82,-(%sp)		| function 82: change a setting or send an event
	jsr	0xF0FF60
	lea	24+512(%sp),%sp
	move.l	%d0,%d3
	move.l	4.w,%a6
	lea	name(%pc),%a1
	moveq	#33,%d0
	jsr	-552(%a6)		| OpenLibrary
	move.l	%d0,%a6
	moveq	#2,%d1
	jsr	-198(%a6)		| Delay
	move.l	%a6,%a1
	move.l	4.w,%a6
	jsr	-414(%a6)		| CloseLibrary
	moveq	#0,%d0
	movem.l	(%sp)+,%d2-%d7/%a2-%a6
	rts
name:	.asciz	"dos.library"
	.align	2
