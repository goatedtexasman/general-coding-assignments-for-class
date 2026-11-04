//*****************************************************************************
// Name:        Kayden Conner
// Course:      CMPS 2433
// Assignment:  Program 3 - Frequency Count Decryption
// Due Date:    Nov. 4, 2026
//
// Program Description:
//     This program reads cipher texts from an input file, decrypts them using frequency analysis,
//     and outputs the decrypted plain texts to both the console and an output file.
//
//
//
// Input:     A file containing the number of test cases followed by the cipher texts, each terminated by a '#'.
//
// Output:    The decrypted plain texts to both the console and an output file.
//
//*****************************************************************************

#include <iostream>
#include <fstream>
#include <string>
using namespace std;

const int ALPHA_SIZE = 27;              // positions 1-26 used, index 0 ignored
const int E_POSITION = 5;               // 'E' is the 5th letter of the alphabet
const string SEPARATOR =
    "_______________________________________________________________";

// Function Prototypes

//-----------------------------------------------------------------------------
// openFiles
// Purpose:    Opens the input and output files for reading and writing.
//
// Receives:   References to ifstream and ofstream objects for input and output files.
//
// Returns:    Nothing
//-----------------------------------------------------------------------------
void openFiles(ifstream& infile, ofstream& outfile);

//-----------------------------------------------------------------------------
// PrintHeading
// Purpose:    Prints a heading to the specified output stream.
//
// Receives:   A reference to an output stream (e.g., cout or an ofstream object).
//
// Returns:    Nothing
//-----------------------------------------------------------------------------
void PrintHeading(ostream& out);

//-----------------------------------------------------------------------------
// CountFrequency
// Purpose:    Counts the frequency of each letter in the given cipher text.
//
// Receives:   The cipher text as a string and an array to store the frequency counts.
//
// Returns:    Nothing
//-----------------------------------------------------------------------------
void CountFrequency(const string& cipherText, int freq[]);

//-----------------------------------------------------------------------------
// FindMaxLocation
// Purpose:    Finds the location of the maximum frequency in the frequency array.
//
// Receives:   The frequency array containing the counts of each letter.
//
// Returns:    The index of the maximum frequency in the array.
//-----------------------------------------------------------------------------
int FindMaxLocation(const int freq[]);

//-----------------------------------------------------------------------------
// ComputeShift
// Purpose:    Computes the shift needed for decryption based on the maximum frequency location.
//
// Receives:   The index of the maximum frequency in the frequency array.
//
// Returns:    The computed shift value.
//-----------------------------------------------------------------------------
int ComputeShift(int maxLocation);

//-----------------------------------------------------------------------------
// Decrypt
// Purpose:    Decrypts the cipher text using the given shift value.
//
// Receives:   The cipher text as a string and the shift value as an integer.
//
// Returns:    The decrypted plain text as a string.
//-----------------------------------------------------------------------------
string Decrypt(const string& cipherText, int shift);

//-----------------------------------------------------------------------------
// PrintResults
// Purpose:    Prints the results of the decryption for a given test case.
//
// Receives:   A reference to an output stream (e.g., cout or an ofstream object), the test case number, the cipher text, and the decrypted plain text.
//
// Returns:    Nothing
//-----------------------------------------------------------------------------
void PrintResults(ostream& out, int testCase, const string& cipherText,
                  const string& plainText);


int main()
{
    ifstream infile;
    ofstream outfile;
    int numCases;
    string cipherText;
    string plainText;
    string message;
    char response;

    openFiles(infile, outfile);

    // heading goes to both the console and the output file
    PrintHeading(cout);
    PrintHeading(outfile);

    infile >> numCases;

    cout << "Number of Test Cases: " << numCases << endl << endl;
    outfile << "Number of Test Cases: " << numCases << endl << endl;

    for (int testCase = 1; testCase <= numCases; testCase++)
    {
        // skip the leftover newline, then read up to the '#' terminator
        infile >> ws;
        getline(infile, cipherText, '#');

        // new array each pass, so every count starts at 0
        int freq[ALPHA_SIZE] = {0};

        CountFrequency(cipherText, freq);
        int maxLocation = FindMaxLocation(freq);
        int shift = ComputeShift(maxLocation);
        plainText = Decrypt(cipherText, shift);

        PrintResults(cout, testCase, cipherText, plainText);
        PrintResults(outfile, testCase, cipherText, plainText);

        // ask the user whether the result reads like English
        do
        {
            cout << "Did the decryption method work? (Y/N): ";
            cin >> response;
            response = toupper(response);
        } while (response != 'Y' && response != 'N');
        cout << endl;

        // echo the prompt and the user's answer into the file
        outfile << "Did the decryption method work? (Y/N): " << response
                << endl << endl;

        if (response == 'Y')
            message = "The decryption method worked.";
        else
            message = "The decryption method did not work.";

        cout << message << endl;
        outfile << message << endl;
    }

    cout << SEPARATOR << endl;
    outfile << SEPARATOR << endl;

    infile.close();
    outfile.close();

    return 0;
}


void openFiles(ifstream& infile, ofstream& outfile)
{
    char inFileName[40];
    char outFileName[40];

    cout << "Enter the input file name: ";
    cin >> inFileName;
    infile.open(inFileName);        // open input file

    cout << "Enter the output file name: ";
    cin >> outFileName;
    outfile.open(outFileName);      // open output file
    cout << endl;
}


void PrintHeading(ostream& out)
{
    out << "Kayden Conner" << endl;
    out << "CMPS 2433 Program 3" << endl << endl;
}


void CountFrequency(const string& cipherText, int freq[])
{
    for (size_t i = 0; i < cipherText.length(); i++)
    {
        char ch = cipherText[i];

        // only count letters A-Z; 'A' - 65 = 0, so add 1 to land in [1..26]
        if (ch >= 'A' && ch <= 'Z')
            freq[ch - 'A' + 1]++;
    }
}


int FindMaxLocation(const int freq[])
{
    int maxLocation = 1;

    for (int i = 2; i < ALPHA_SIZE; i++)
    {
        if (freq[i] > freq[maxLocation])
            maxLocation = i;
    }

    return maxLocation;
}


int ComputeShift(int maxLocation)
{
    // distance from 'E' to the most frequent letter, turned into a
    // forward (positive) shift so % never sees a negative number
    return (26 - (maxLocation - E_POSITION)) % 26;
}


string Decrypt(const string& cipherText, int shift)
{
    string plainText = "";

    for (size_t i = 0; i < cipherText.length(); i++)
    {
        char ch = cipherText[i];

        if (ch >= 'A' && ch <= 'Z')
        {
            int position = ch - 'A';
            int newPosition = (position + shift) % 26;
            plainText += (char)(newPosition + 'A');
        }
        else
            plainText += ch;       // spaces, newlines, punctuation unchanged
    }

    return plainText;
}


void PrintResults(ostream& out, int testCase, const string& cipherText,
                  const string& plainText)
{
    out << SEPARATOR << endl << endl;
    out << "Test Case " << testCase << " Cipher Text: " << endl;
    out << cipherText << endl << endl;
    out << "PlainText:" << endl;
    out << plainText << endl << endl;
}
