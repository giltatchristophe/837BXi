/*******************************************************************************
	DeltaT_Xi_StoreData.c by Jeff J Patterson, 10AUG22
   Imagenex Technology Corp.

   Command Prompt test program for communicating with the Model 837AXi/837BXi
   multibeam sonar head via TCP/IP functions.

   v1.00 - initial release ............................................ 11AUG22
         - uses Data Format 11 --> 16 Bits, 500 data points
           --> please note that this code does not support other formats

*******************************************************************************/

#define _WINSOCK2API_	//tell windows to include winsock2.h, not winsock.h

#include <windows.h>
#include <windowsx.h>
#include <winbase.h>
#include <stdio.h>
#include <conio.h>
#include <dir.h>
#include <string.h>
#include <sys\timeb.h>
#include <time.h>
#include <winsock2.h>

#define VERSIONINFO "Xi_StoreData v1.00 (11AUG22)"

#define IPADDR "192.168.0.2"
#define PORT 4040

void ErrorFunction(void);
void OpenRecordFile(void);
void CloseRecordFile(void);
void MakeAutoIGXFile(void);
void WritePingToFile(void);
void GetDateTime(void);
void ReadINIFile(void);
void WriteINIFile(void);
void CalcPeriod(void);
void SetSwitchesIMXD(void);
BOOL SendTCPSonarSwitchesIMXD(void);
BOOL RecvTCPSonarDataIMXU(void);
int CalcAutoPulseLength(int range);

char ip_addr[20];
char ser_sw[128];
char ser_sw_ping[1024];
char ser_sw_tcp[2000];
char ser_buf_tcp[9000];
unsigned char RawSonarPackets[100000];
int RawSonarPackets_ctr = 0;
int TotalRawSonarPackets = 0;

char hdr_type;
int nToRead_tcp;
int send_packet_number;
int recv_packet_number;
int max_packet_number;
int ping_number;

WORD wVersionRequested;
WSADATA wsaData;
SOCKET sock;
SOCKADDR_IN sin;

unsigned short int port = PORT;

char filebuf[256];

char RecordFileName[256] = "";
HANDLE RecordFileHandle;
int  RecordFileOpen = FALSE;
char disk_date[20];
char disk_time[20];
char date_time[40];
char clock_milliseconds_buf[6];
int clock_sec;
int old_clock_sec;
int nRecBytes = 0;
int rep_rate;

int range = 100;
int gain = 10;
int pulse_length = 600;
int filter = 3;

BOOL record_to_file = TRUE;

int main(void) {
   register int i;
   BOOL recv;
	int return_val;

	ReadINIFile();

	printf("IP Address: %s\n",ip_addr);
	printf("Port:       %d\n",port);
   printf("Range:      %dm\n",range);
   printf("Gain:       %ddB\n",gain);

	wVersionRequested = MAKEWORD(2, 2);

   return_val = WSAStartup(wVersionRequested, &wsaData);

   if(return_val!=0) {
   	printf("WSAStartup() failed!\n");
		ErrorFunction();
      return 1;
   }

   sock = socket(PF_INET, SOCK_STREAM, 0);
   if (sock == INVALID_SOCKET) {
   	printf("socket() failed!\n");
		ErrorFunction();
      return 1;
   }

   sin.sin_family = AF_INET;
   sin.sin_addr.s_addr = inet_addr(ip_addr);
   sin.sin_port = htons(port);
   return_val = connect(sock, (LPSOCKADDR)&sin, sizeof(sin));
   if (return_val == SOCKET_ERROR) {
   	printf("\nconnect() failed!\n");
		ErrorFunction();
      return 1;
   }

	nToRead_tcp = 8676;
	send_packet_number = 0;
	recv_packet_number = 0;
	ping_number = 0;

   pulse_length = CalcAutoPulseLength(range);

	if(record_to_file) OpenRecordFile();

	while(!kbhit()) {
      if(send_packet_number==0) {
         GetDateTime();
         printf("\n\nSend Switches...    %dm, %ddB\n",range,gain);
      }
      if(SendTCPSonarSwitchesIMXD()==TRUE) {
   	   recv = FALSE;
      	RecvTCPSonarDataIMXU();
   	   if(ser_buf_tcp[0]=='I' && ser_buf_tcp[1]=='M' &&
      	   ser_buf_tcp[2]=='X' && ser_buf_tcp[3]=='U') {
         	recv = TRUE;
	         recv_packet_number = (ser_buf_tcp[9]<<8) | ser_buf_tcp[8];
            for(i=0;i<nToRead_tcp;i++) {
               RawSonarPackets[RawSonarPackets_ctr++] = ser_buf_tcp[i];
            }
         }
      }
      if(recv_packet_number>=max_packet_number) {

         CalcPeriod();

         TotalRawSonarPackets = RawSonarPackets_ctr;

         //DecodeIMXUSonarPackets();

         if(RecordFileOpen) {
            WritePingToFile();
            printf("\nWriting to file: %s - %d kbytes",RecordFileName,nRecBytes/1024);
         }

         send_packet_number = 0;
      }
      if(recv==TRUE) {
      	if(recv_packet_number==send_packet_number) send_packet_number++;
         if(send_packet_number>max_packet_number) send_packet_number = 0;
      }
	}

	if(record_to_file) CloseRecordFile();

   return_val = closesocket(sock);
   if (return_val == SOCKET_ERROR) {
   	printf("closesocket() failed!\n");
		ErrorFunction();
      return 1;
   }

   WSACleanup();

   getch();
   printf("\n\nPress any key to exit.");
   getch();

   WriteINIFile();

   return 0;
}

void ErrorFunction(void)
{
   printf("\n\nPress any key to exit.");
   getch();
}

void OpenRecordFile(void)
{
	OPENFILENAME SaveFileName;

	// We first initialize all elements to zero
	memset(&SaveFileName, 0, sizeof(OPENFILENAME));

	RecordFileName[0] = '\0';
	// Now we will elements of the structure
	SaveFileName.hwndOwner         = NULL;
	SaveFileName.nFilterIndex      = 1;
	SaveFileName.lpstrFile         = (LPSTR)RecordFileName;
	SaveFileName.nMaxFile          = sizeof(RecordFileName);
	SaveFileName.Flags             = OFN_HIDEREADONLY | \
												OFN_EXTENSIONDIFFERENT | \
												OFN_OVERWRITEPROMPT | \
												OFN_PATHMUSTEXIST;
	SaveFileName.lpstrDefExt       = "IGX";
	SaveFileName.lStructSize       = sizeof(OPENFILENAME);

   MakeAutoIGXFile();
   SaveFileName.nFileExtension = (WORD)(strlen(RecordFileName)-3);

   RecordFileHandle = CreateFile(SaveFileName.lpstrFile,
         								GENERIC_WRITE,
      		            			0,                    // exclusive access
            		      		 	NULL,                 // no security attrs
                  				 	CREATE_ALWAYS,
                  				 	FILE_ATTRIBUTE_NORMAL,
      		            		 	NULL );

   if(RecordFileHandle==(HANDLE)-1) RecordFileOpen = FALSE;
   else RecordFileOpen = TRUE;
}

void CloseRecordFile(void)
{
	CloseHandle(RecordFileHandle);
	RecordFileOpen = FALSE;
}

void MakeAutoIGXFile(void)
{
	register int i;
   char ftype[256];
   struct ffblk ffblk;
   int done;
   unsigned long num,nummax;
   char *ptr;
   char buf[256];

   for(i=0;i<256;i++) RecordFileName[i] = 0;

   GetDateTime();

   RecordFileName[0] = date_time[0];
   RecordFileName[1] = date_time[1];
   RecordFileName[2] = date_time[3];
   RecordFileName[3] = date_time[4];
   RecordFileName[4] = date_time[5];
   RecordFileName[5] = date_time[7];
   RecordFileName[6] = date_time[8];
   RecordFileName[7] = date_time[9];
   RecordFileName[8] = date_time[10];
	strcat((LPSTR)RecordFileName,"-");
	strcat((LPSTR)RecordFileName,"????");
	strcat((LPSTR)RecordFileName,".IGX");

   nummax = 0;
   strcpy(ftype,(LPSTR)RecordFileName);
   done = findfirst(ftype,&ffblk,0);
   while(!done) {
		strcpy(buf,ffblk.ff_name);
      ptr = &buf[10];
      buf[14] = 0;
      num = atol(ptr);
      if(num>nummax) nummax = num;
      done = findnext(&ffblk);
   }
   nummax++;
   if(nummax>9999) nummax = 9999;
   sprintf(buf,"%04lu",nummax);

   RecordFileName[10] = buf[0];
   RecordFileName[11] = buf[1];
   RecordFileName[12] = buf[2];
   RecordFileName[13] = buf[3];
}

void WritePingToFile(void)
{
   //
   //.IGX File --> 837AXi/837BXi Raw Data File Format
	//

	PBYTE pbBuf;
	register int i;
	int pbctr,nBytes,temp;
	DWORD dwBytesWritten;
   int num_sonar_bytes;
	int num_ping_file_header_bytes;
   int num_device_offset_bytes;
	int num_internal_sensor_bytes;
   int num_external_sensor_bytes;
   WORD *wptr;    //16-bit pointer
   int *nptr;     //32-bit pointer
   float *fptr;   //32-bit pointer, floating point
   double *dptr;  //64-bit pointer, double precision floating point
   char buf[50];
   float ftemp;
   static int last_nBytes = 0;

	num_ping_file_header_bytes = 2048;
   num_device_offset_bytes = 1024;
   num_internal_sensor_bytes = 0;
   num_external_sensor_bytes = 0;

   num_sonar_bytes = TotalRawSonarPackets;

   nBytes  = num_ping_file_header_bytes;	//Ping File Header
	nBytes += num_device_offset_bytes;		//Device Offsets
   nBytes += num_sonar_bytes;					//Raw Sonar data packets
   nBytes += num_internal_sensor_bytes;	//Sesnor Data from sonar head
   nBytes += num_external_sensor_bytes;	//Sensor Data from serial port (i.e. TSS1)
                  								//Video Bytes (appended to the end of each ping)

   last_nBytes = nBytes;                                          

	pbBuf = (PBYTE)LocalAlloc(LMEM_FIXED,nBytes);
	for(i=0;i<nBytes;i++) pbBuf[i] = 0;

   //------------------ Ping File Header - Bytes 0-2047 ------------------------
	pbBuf[0] = 'I';
	pbBuf[1] = 'G';
	pbBuf[2] = 'X';
   pbBuf[3] = 2;              // Sonar Type
                              // 0 = Reserved
                              // 1 = 965A
                              // 2 = 837AXi/837BXi
                              // 3 = DT101Xi
                              // 4 = DT102Xi
                              // 5 = TS360

   //Total Bytes this ping
   nptr = (int*)&pbBuf[4];		//Bytes 4-7
   *nptr = nBytes;  				//LSB,MIDL,MIDH,MSB --> Little-Endian

	wptr = (WORD*)&pbBuf[8];	//Bytes 8-9
   *wptr = 1;	               //LSB,MSB --> IGX File Version = 1.01

   //Ping Timestamp --> ASCII - 18 bytes
   buf[0] = disk_date[3];  //M
   buf[1] = disk_date[4];  //M
   buf[2] = disk_date[5];  //M
   buf[3] = 0;
   temp = 1;
	if(strcmpi(buf,"JAN")==0) temp = 1;
	else if(strcmpi(buf,"FEB")==0) temp = 2;
	else if(strcmpi(buf,"MAR")==0) temp = 3;
	else if(strcmpi(buf,"APR")==0) temp = 4;
	else if(strcmpi(buf,"MAY")==0) temp = 5;
	else if(strcmpi(buf,"JUN")==0) temp = 6;
	else if(strcmpi(buf,"JUL")==0) temp = 7;
	else if(strcmpi(buf,"AUG")==0) temp = 8;
	else if(strcmpi(buf,"SEP")==0) temp = 9;
	else if(strcmpi(buf,"OCT")==0) temp = 10;
	else if(strcmpi(buf,"NOV")==0) temp = 11;
	else if(strcmpi(buf,"DEC")==0) temp = 12;
   sprintf(buf,"%02d",temp);
   pbBuf[10] = disk_date[0];						//D
   pbBuf[11] = disk_date[1];						//D
   pbBuf[12] = buf[0];								//M
   pbBuf[13] = buf[1];								//M
   pbBuf[14] = disk_date[7];						//Y
   pbBuf[15] = disk_date[8];						//Y
   pbBuf[16] = disk_date[9];						//Y
   pbBuf[17] = disk_date[10];						//Y
   pbBuf[18] = disk_time[0];						//H
   pbBuf[19] = disk_time[1];						//H
   pbBuf[20] = disk_time[3];						//M
   pbBuf[21] = disk_time[4];  					//M
   pbBuf[22] = disk_time[6];  					//S
   pbBuf[23] = disk_time[7];  					//S
   pbBuf[24] = clock_milliseconds_buf[1];  	//msec
   pbBuf[25] = clock_milliseconds_buf[2];  	//msec
   pbBuf[26] = clock_milliseconds_buf[3];    //msec
   pbBuf[27] = '0';

   pbBuf[28] = 0;

	for(i=0;i<30;i++) buf[i] = 0;
   strcpy(buf,VERSIONINFO);
   for(i=0;i<30;i++) pbBuf[29+i] = buf[i];	//Program Version (ASCII - 30 bytes)

   nptr = (int*)&pbBuf[59];   //Bytes 59-62
   *nptr = last_nBytes;	  	   //LSB,MIDL,MIDH,MSB --> Byte Offset to previous ping "IGX" header

	pbBuf[63] = 0x00;    //Status Byte 1
                        //Bit 0: 1 = video available
                        //Bit 1: 1 = internal sensors available
                        //Bit 2: 1 = external sensor available
                        //Bit 3-7: Reserved - always 0

	pbBuf[64] = 0;       //Status Byte 2

	pbBuf[65] = 0x00;    //Status Byte 3
                        //Bit 0: 1 = GPS available
                        //Bit 1: 1 = PRH data available
                        //Bit 2: 1 = Heave available
                        //Bit 3: 1 = HDT available
                        //Bit 4-7: Reserved - always 0

	pbBuf[66] = 0;       //Status Byte 4
	pbBuf[67] = 0;       //Status Byte 5
	pbBuf[68] = 0;       //Status Byte 6
	pbBuf[69] = 0;       //Status Byte 7
	pbBuf[70] = 0;       //Status Byte 8

   nptr = (int*)&pbBuf[71];   //Bytes 71-74
   *nptr = 0;                 //LSB,MIDL,MIDH,MSB --> Video Frame Length

	//Ping File Header Length
   nptr = (int*)&pbBuf[75];	//Bytes 75-78
   *nptr = num_ping_file_header_bytes;

   //Byte offset to Device Offsets
   nptr = (int*)&pbBuf[79];	//Bytes 79-82
   *nptr = num_ping_file_header_bytes;

	//Device Offsets Length
   nptr = (int*)&pbBuf[83];	//Bytes 83-86
   *nptr = num_device_offset_bytes;

   //Byte offset to Sonar Packets
   nptr = (int*)&pbBuf[87];	//Bytes 87-90
   *nptr = num_ping_file_header_bytes+num_device_offset_bytes;

	//Sonar Packets Length
   nptr = (int*)&pbBuf[91];	//Bytes 91-94
   *nptr = num_sonar_bytes;

   //Byte offset to Internal Sensors
   nptr = (int*)&pbBuf[95];   //Bytes 95-98
   *nptr = num_ping_file_header_bytes+num_device_offset_bytes+num_sonar_bytes;

   //Internal Sensors Length
   nptr = (int*)&pbBuf[99];	//Bytes 99-102
   *nptr = num_internal_sensor_bytes;

   //Byte offset to External Sensors (serial data, i.e. TSS1 strings)
   nptr = (int*)&pbBuf[103];   //Bytes 103-106
   *nptr = num_ping_file_header_bytes+num_device_offset_bytes+num_sonar_bytes+num_internal_sensor_bytes;

   //External Sensors Length
   nptr = (int*)&pbBuf[107];	//Bytes 107-110
   *nptr = num_external_sensor_bytes;

   //Bytes 111-318 - Reserved - 208 bytes

   pbBuf[319] = 0;   //transducer down/up, normal/overlapped

	pbBuf[320] = (BYTE)gain;

   fptr = (float*)&pbBuf[321];	   //Bytes 321-324
   *fptr = 0.0;                     //Profile Tilt Angle (degrees)

   fptr = (float*)&pbBuf[325];	   //Bytes 325-328
   *fptr = 0.0;                     //Range Offset (meters)

   fptr = (float*)&pbBuf[329];	   //Bytes 329-332
   *fptr = 0.06;                    //one-way absorption --> 260kHz: 0.06dB/m

   pbBuf[333] = 0;                  //number of averaged pings

	nptr = (int*)&pbBuf[334];  	   //Bytes 334-337
   *nptr = pulse_length;            //pulse_length (microseconds)

   fptr = (float*)&pbBuf[338];	   //Bytes 338-341
   *fptr = 1500.0;                  //Sound Velocity at transducer face (m/s)

   fptr = (float*)&pbBuf[342];	   //Bytes 342-345
   *fptr = 260000.0;                //Acoustic Transmit Frequency (Hz)

	fptr = (float*)&pbBuf[346];	   //Bytes 346-349
   *fptr = (float)(0.001*rep_rate); //Sonar Ping Repetition Rate (seconds)

   pbBuf[350] = 50;                 //Display Gain --> 50 percent

	wptr = (WORD*)&pbBuf[351];		   //Bytes 351-352
   *wptr = 240;                     //number of beams

	nptr = (int*)&pbBuf[353];		   //Bytes 353-356
   *nptr = 500;				         //samples per beam

	fptr = (float*)&pbBuf[357];	   //Bytes 357-360
   *fptr = 120.0;  	               //sector size (degrees)

	fptr = (float*)&pbBuf[361];	   //Bytes 361-364
   *fptr = 0.0;	                  //start angle

	fptr = (float*)&pbBuf[365];	   //Bytes 365-368
   *fptr = 0.5;	                  //angle increment --> 120 degrees / 240 beams

	fptr = (float*)&pbBuf[369];	   //Bytes 369-372
   *fptr = (float)(range);          //acoustic operating range (meters)

	fptr = (float*)&pbBuf[373];	   //Bytes 373-376
   *fptr = (float)(range/500);      //range resolution (meters)

	nptr = (int*)&pbBuf[377];		   //Bytes 377-380
   *nptr = ping_number;				   //ping number

	fptr = (float*)&pbBuf[381];	   //Bytes 381-384
   *fptr = 0.0;                     //altitude (meters)

   pbBuf[385] = 8;                  //Bytes 385
                                    //Intensity Data Width (Bits)

	fptr = (float*)&pbBuf[386];	   //Bytes 386-389
   *fptr = 1500.0;   			      //average water column sound velocity (m/s)

   fptr = (float*)&pbBuf[390];      //Bytes 390-393
   *fptr = 0.0;                     //Sonar Depth (meters)
                                    //same as Z-Offset (Bytes 442-445)

   dptr = (double*)&pbBuf[394];     //Bytes 394-401
   *dptr = 0.0;                     //Latitude (degrees)

   dptr = (double*)&pbBuf[402];     //Bytes 402-409
   *dptr = 0.0;                     //Longitude (degrees)

   fptr = (float*)&pbBuf[410];      //Bytes 410-413
   *fptr = 0.0;                     //Ships Speed (knots)

   fptr = (float*)&pbBuf[414];      //Bytes 414-417
   *fptr = 0.0;                     //Ships Course (degrees)

   fptr = (float*)&pbBuf[418];      //Bytes 418-421
   *fptr = 49.2;                     //Heading (degrees)

   fptr = (float*)&pbBuf[422];      //Bytes 422-425
   *fptr = 0.0;                     //Pitch (degrees)

   fptr = (float*)&pbBuf[426];      //Bytes 426-429
   *fptr = 0.0;                     //Roll (degrees)

   fptr = (float*)&pbBuf[430];      //Bytes 430-433
   *fptr = 0.0;                     //Heave (meters)

	fptr = (float*)&pbBuf[434];      //Bytes 434-437
   *fptr = 0.0;				         //X-Offset (meters)

   fptr = (float*)&pbBuf[438];      //Bytes 438-441
   *fptr = 0.0;				         //Y-Offset (meters)

   fptr = (float*)&pbBuf[442];      //Bytes 442-445
   *fptr = 0.0;					      //Z-Offset (meters)
                                    //same as Sonar Depth (Bytes 390-393)

   //----------- Convert Pitch, Roll and Heading to legacy format --------------
   //
   // Uncomment this section if using Pitch, Roll Or Heading fields
   // - make sure to set Bits 1 and 3 in Status Byte 3
   //
   /*
   pbBuf[446] = 4;               //sensor type = TSS1

   fptr = (float*)&pbBuf[422];   //Pitch value from Bytes 422-425
   ftemp = *fptr;
   if(ftemp<0.0) temp = (int)(ftemp*65536/360.0 + 65536);
   else temp = (int)(ftemp*65536/360.0);
   pbBuf[447] = (temp&0x00FF);
   pbBuf[448] = (temp&0xFF00)>>8;

   fptr = (float*)&pbBuf[426];   //Roll value from Bytes 426-429
   ftemp = *fptr;
   if(ftemp<0.0) temp = (int)(ftemp*65536/360.0 + 65536);
   else temp = (int)(ftemp*65536/360.0);
   pbBuf[449] = (temp&0x00FF);
   pbBuf[450] = (temp&0xFF00)>>8;

   fptr = (float*)&pbBuf[418];   //Heading value from Bytes 418-421
   ftemp = *fptr;
   if(ftemp<0.0) temp = (int)(ftemp*65536/360.0 + 65536);
   else temp = (int)(ftemp*65536/360.0);
   pbBuf[451] = (temp&0x00FF);
   pbBuf[452] = (temp&0xFF00)>>8;

   pbBuf[453] = 0;
   pbBuf[454] = 0;
   */
   //---------------------------------------------------------------------------

   //Bytes 455-2047 - Reserved - 1593 bytes

   //---------------------------------------------------------------------------

   //-------------------- Device List - Bytes 2048-3071 ------------------------
   // not used
   //---------------------------------------------------------------------------

   //------------------ Raw Sonar Data - Bytes 3072-39311 ----------------------
   pbctr = num_ping_file_header_bytes + num_device_offset_bytes;
   for(i=0;i<num_sonar_bytes;i++) pbBuf[pbctr++] = RawSonarPackets[i];
   //---------------------------------------------------------------------------

   //------------------------ Internal Sensor Data -----------------------------
   // not used
   //---------------------------------------------------------------------------

   //------------------------ External Sensor Data -----------------------------
   // not used
   //---------------------------------------------------------------------------

   //---------------------------- Video Frame ----------------------------------
   // not used
   //---------------------------------------------------------------------------

   WriteFile(RecordFileHandle,(PBYTE) &pbBuf[0],nBytes,&dwBytesWritten,NULL);
   nRecBytes += dwBytesWritten;

	LocalFree((HLOCAL)pbBuf);
}

void GetDateTime(void)
{
	struct tm *timeptr;
	struct timeb t;
	time_t secsnow;
	char *month;
   int clock_milliseconds;

	time(&secsnow);
	timeptr = localtime(&secsnow);
	ftime(&t);
	clock_milliseconds = t.millitm;   
	clock_sec = timeptr->tm_sec;

	if(clock_sec!=old_clock_sec) {
		old_clock_sec = clock_sec;
		switch(timeptr->tm_mon) {
			case (0)  : month = "JAN"; break;
			case (1)  : month = "FEB"; break;
			case (2)  : month = "MAR"; break;
			case (3)  : month = "APR"; break;
			case (4)  : month = "MAY"; break;
			case (5)  : month = "JUN"; break;
			case (6)  : month = "JUL"; break;
			case (7)  : month = "AUG"; break;
			case (8)  : month = "SEP"; break;
			case (9)  : month = "OCT"; break;
			case (10) : month = "NOV"; break;
			case (11) : month = "DEC"; break;
		}

		sprintf(disk_date,"%02d-%s-%04d",timeptr->tm_mday,month,
      											1900+timeptr->tm_year);
		sprintf(disk_time,"%02d:%02d:%02d",timeptr->tm_hour,timeptr->tm_min,timeptr->tm_sec);
		strcpy(date_time,disk_date);
		strcat(date_time,"  ");
		strcat(date_time,disk_time);
	}

	sprintf(clock_milliseconds_buf,".%03d",clock_milliseconds);
}

void ReadINIFile(void)
{
	char szBuf[80];
	int temp;

	getcwd(filebuf, MAXPATH);
	if(filebuf[strlen(filebuf)-1] != 0x5C) strcat(filebuf,"\\");
	strcat(filebuf,"DeltaT_Xi_StoreData.INI");

	GetPrivateProfileString("Settings", "IPAddress",
		 "192.168.0.2", szBuf, sizeof(szBuf), filebuf);
   strcpy(ip_addr,szBuf);
   if(strlen(ip_addr)==0) strcpy(ip_addr,"192.168.0.2");

	GetPrivateProfileString("Settings", "Range",
		 "30", szBuf, sizeof(szBuf), filebuf);
	temp = atoi(szBuf);
   switch(temp) {
   	case   5: range =   5; break;
   	case  10: range =  10; break;
   	case  20: range =  20; break;
   	case  30: range =  30; break;
   	case  40: range =  40; break;
   	case  50: range =  50; break;
   	case  60: range =  60; break;
   	case  80: range =  80; break;
   	case 100: range = 100; break;
      case 150: range = 150; break;
		default:  range =  30; break;
   }

	GetPrivateProfileString("Settings", "Gain",
		 "3", szBuf, sizeof(szBuf), filebuf);
	gain = atoi(szBuf);
	if(gain<0 || gain>20) gain = 3;
}

void WriteINIFile(void)
{
	char buf[20];

	WritePrivateProfileString("Settings","IPAddress", ip_addr, filebuf);

	itoa(range,buf,10);
	WritePrivateProfileString("Settings","Range", buf, filebuf);

	itoa(gain,buf,10);
	WritePrivateProfileString("Settings","Gain", buf, filebuf);
}

struct timeb tbuf_t;
unsigned long tbuf_time,old_tbuf_time;
unsigned long tbuf_milli,old_tbuf_milli;
unsigned long period,avg_period;
int CP_ctr = 0;
void CalcPeriod(void)
{
	old_tbuf_time = tbuf_time;
	old_tbuf_milli = tbuf_milli;
	ftime(&tbuf_t);
	tbuf_time = tbuf_t.time;
	tbuf_milli = tbuf_t.millitm;
	period = tbuf_time - old_tbuf_time;
	period = 1000 * period;
	period = period + tbuf_milli - old_tbuf_milli;

	avg_period += period;
	CP_ctr++;
	if(CP_ctr>=10) {
		CP_ctr = 0;
		avg_period = avg_period/10;
		if(avg_period>10000) avg_period = 0;
		rep_rate = (int)(avg_period);
      if(rep_rate>2000) rep_rate = 2000;
		avg_period = 0;
	}
}

BOOL SendTCPSonarSwitchesIMXD(void)
{
   register int i;
   int num_bytes;
   int Ret,nBytes,nLeft,index;
   int tcp_send_err;

   //---------------------------------------------------------------------------
   //Data Format = 11   (16 Bits, 500 data points)
   //
   max_packet_number = 3;        //0: 128+1024+1024+6500 = 8676
                                 //1: 128+8548 = 8676
                                 //2: 128+8548 = 8676
                                 //3: 128+8404 + (144 zero fill) = 8676
   nToRead_tcp = 8676;
   //---------------------------------------------------------------------------

   num_bytes = 128;

	SetSwitchesIMXD();
	for(i=0;i<num_bytes;i++) ser_sw_tcp[i] = ser_sw[i];
   for(i=0;i<1024;i++) ser_sw_tcp[128+i] = ser_sw_ping[i];

   //non-overlapped mode
   if(send_packet_number==0) {
      RawSonarPackets_ctr = 0;
      for(i=0;i<128;i++) RawSonarPackets[RawSonarPackets_ctr++] = ser_sw[i];
      for(i=0;i<1024;i++) RawSonarPackets[RawSonarPackets_ctr++] = ser_sw_ping[i];
   }
   else {
      for(i=0;i<128;i++) RawSonarPackets[RawSonarPackets_ctr++] = ser_sw[i];
   }

   if(send_packet_number==0) nBytes = 128+1024;
   else nBytes = 128;

   nLeft = nBytes;
   index = 0;

   while(nLeft>0) {
      if((Ret = send(sock, &ser_sw_tcp[index], nLeft, 0)) == SOCKET_ERROR)
      {
         tcp_send_err = WSAGetLastError();
         printf("TCP send error: %d\n",tcp_send_err);
         return FALSE;
      }
      nLeft-=Ret;
      index+=Ret;
   }

   return TRUE;
}

void SetSwitchesIMXD(void)
{
   register int i;
   WORD *wptr;       //16-bit pointer
   DWORD *dwptr;     //32-bit pointer
   float *fptr;      //32-bit pointer, floating point
   float ftemp;
   int temp;

   for(i=0;i<128;i++) ser_sw[i] = 0;

	ser_sw[0] = 'I';
	ser_sw[1] = 'M';
	ser_sw[2] = 'X';
	ser_sw[3] = 'D';                          //'D' for Down Telemetry

   wptr = (WORD*)&ser_sw[4];                 //Command Type Header = 1
   *wptr = (WORD)(1);

   wptr = (WORD*)&ser_sw[6];                 //Command Type Version = 0
   *wptr = (WORD)(0);

   wptr = (WORD*)&ser_sw[8];                 //Transaction Number
   *wptr = (WORD)send_packet_number;

   ser_sw[10] = 0;                           //Head ID

   ser_sw[11] = 0;                           //Reserved

   dwptr = (DWORD*)&ser_sw[12];              //Max Transaction Bytes
   *dwptr = (DWORD)nToRead_tcp;              //8676

   wptr = (WORD*)&ser_sw[16];                //Data Format
   *wptr = 11;

   //---------------------------------------------------------------------------

   for(i=0;i<1024;i++) ser_sw_ping[i] = 0;

   dwptr = (DWORD*)&ser_sw_ping[0];                //Sonar Command
   *dwptr = (DWORD)(0);                            //default = 0

   dwptr = (DWORD*)&ser_sw_ping[4];                //Sensor Command
   *dwptr = (DWORD)(0);                            //default = 0

	fptr = (float*)&ser_sw_ping[8];                 //Operating Range in meters
   *fptr = (float)(range);

	fptr = (float*)&ser_sw_ping[12];                //Range Offset in meters
   *fptr = 0.0;

	fptr = (float*)&ser_sw_ping[16];                //Frequency in Hz
   *fptr = 260000.0;

	fptr = (float*)&ser_sw_ping[20];                //Absorption - one way in dB/m
   *fptr = 0.06;                                   //0.06dB/m for 260kHz

	fptr = (float*)&ser_sw_ping[24];                //Pulse Length in seconds
   *fptr = (float)(0.000001*pulse_length);

	fptr = (float*)&ser_sw_ping[28];                //Transmit Delay in seconds
   *fptr = (float)(0.0);

   wptr = (WORD*)&ser_sw_ping[32];                 //Data Points
   *wptr = 500;

   ser_sw_ping[34] = 16;                           //Data Bits

   ser_sw_ping[35] = 0;                            //Reserved

   dwptr = (DWORD*)&ser_sw_ping[36];               //Filter
   *dwptr = (DWORD)(filter+1);                     //+1 because 0 is N/A

	fptr = (float*)&ser_sw_ping[40];                //Requested Base Sample Resolution
   *fptr = 0.01;

   wptr = (WORD*)&ser_sw_ping[44];                 //Gain in dB
   *wptr = (WORD)gain;

   wptr = (WORD*)&ser_sw_ping[46];                 //Reserved
   *wptr = 0;

	fptr = (float*)&ser_sw_ping[48];                //External Trigger Delay
   *fptr = (float)(0.0);

   //Bytes 52-1023 - Reserved - always 0
}

BOOL RecvTCPSonarDataIMXU(void)
{
   int Ret,nLeft,index;
   int tcp_recv_err;

	nLeft = nToRead_tcp;
   index = 0;
	while(nLeft>0) {
   	if((Ret = recv(sock, (char FAR *)&ser_buf_tcp[index], nLeft, 0)) == SOCKET_ERROR)
      {
	     	tcp_recv_err = WSAGetLastError();
         printf("TCP receive error: %d\n",tcp_recv_err);
      	return FALSE;
      }
      nLeft-=Ret;
      index+=Ret;
   }

   return TRUE;
}

int CalcAutoPulseLength(int range)
{
   int pl;

	switch(range) {
		case 1:   pl = 30;          //1.5m
                filter = 0;       //30kHz
                break;
      case 3:   pl = 30;          //3m
                filter = 0;       //30kHz
                break;
		case 5:	 pl = 30;          //5m
                filter = 0;       //30kHz
                break;
		case 10:	 pl = 30;          //10m
                filter = 0;       //30kHz
                break;
		case 20:  pl = 60;          //20m
                filter = 1;       //15kHz
                break;
		case 30:	 pl = 200;         //30m
                filter = 9;       //5.0kHz
                break;
		case 40:	 pl = 300;         //40m
                filter = 8;       //3.0kHz
                break;
		case 50:	 pl = 300;         //50m
                filter = 8;       //3.0kHz
                break;
		case 60:	 pl = 300;         //60m
                filter = 8;       //3.0kHz
                break;
		case 80:	 pl = 600;         //80m
                filter = 3;       //2kHz
                break;
		case 100: pl = 600;         //100m
                filter = 3;       //2kHz
                break;
		case 150: pl = 1200;        //150m
                filter = 11;      //1kHz
                break;
		case 200: pl = 1200;        //200m
                filter = 11;      //1kHz
                break;
		case 250: pl = 1200;        //250m
                filter = 11;      //1kHz
                break;
      default:  pl = 600;         //100m
                filter = 3;       //2kHz
                break;
	}

   return pl;
}

