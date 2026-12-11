#pragma once
#include <cstdarg>
namespace Eloquent {
    namespace ML {
        namespace Port {
            class FishClassifier {
                public:
                    /**
                    * Predict class for features vector
                    */
                    int predict(float *x) {
                        uint8_t votes[3] = { 0 };
                        // tree #1
                        if (x[1] <= 0.0008769580163061619) {
                            if (x[0] <= 0.040599400177598) {
                                votes[0] += 1;
                            }

                            else {
                                if (x[2] <= 8.304604530334473) {
                                    votes[2] += 1;
                                }

                                else {
                                    if (x[3] <= -0.04078752547502518) {
                                        votes[1] += 1;
                                    }

                                    else {
                                        votes[1] += 1;
                                    }
                                }
                            }
                        }

                        else {
                            votes[2] += 1;
                        }

                        // tree #2
                        if (x[2] <= 17.97681713104248) {
                            if (x[2] <= 9.340640783309937) {
                                votes[2] += 1;
                            }

                            else {
                                votes[1] += 1;
                            }
                        }

                        else {
                            if (x[0] <= 0.014913199935108423) {
                                votes[0] += 1;
                            }

                            else {
                                votes[0] += 1;
                            }
                        }

                        // tree #3
                        if (x[2] <= 17.97681713104248) {
                            if (x[1] <= 0.0007902624929556623) {
                                if (x[1] <= -0.0004402464401209727) {
                                    votes[2] += 1;
                                }

                                else {
                                    votes[1] += 1;
                                }
                            }

                            else {
                                votes[2] += 1;
                            }
                        }

                        else {
                            if (x[2] <= 19.581146240234375) {
                                votes[0] += 1;
                            }

                            else {
                                votes[0] += 1;
                            }
                        }

                        // tree #4
                        if (x[2] <= 17.770801544189453) {
                            if (x[0] <= 0.20716574043035507) {
                                if (x[1] <= -0.00020384731760714203) {
                                    votes[1] += 1;
                                }

                                else {
                                    votes[1] += 1;
                                }
                            }

                            else {
                                votes[2] += 1;
                            }
                        }

                        else {
                            votes[0] += 1;
                        }

                        // tree #5
                        if (x[1] <= 0.001433421391993761) {
                            if (x[2] <= 17.97681713104248) {
                                if (x[1] <= -0.001610344639630057) {
                                    votes[2] += 1;
                                }

                                else {
                                    if (x[1] <= -0.00022614999761572108) {
                                        votes[1] += 1;
                                    }

                                    else {
                                        votes[1] += 1;
                                    }
                                }
                            }

                            else {
                                if (x[0] <= 0.014913199935108423) {
                                    votes[0] += 1;
                                }

                                else {
                                    votes[0] += 1;
                                }
                            }
                        }

                        else {
                            votes[2] += 1;
                        }

                        // tree #6
                        if (x[2] <= 18.04379177093506) {
                            if (x[0] <= 0.24281922727823257) {
                                votes[1] += 1;
                            }

                            else {
                                votes[2] += 1;
                            }
                        }

                        else {
                            votes[0] += 1;
                        }

                        // tree #7
                        if (x[0] <= 0.22458673268556595) {
                            if (x[0] <= 0.0400305325165391) {
                                votes[0] += 1;
                            }

                            else {
                                votes[1] += 1;
                            }
                        }

                        else {
                            votes[2] += 1;
                        }

                        // tree #8
                        if (x[0] <= 0.20693500339984894) {
                            if (x[1] <= 1.1283035746600945e-05) {
                                if (x[0] <= 0.0569817004725337) {
                                    votes[0] += 1;
                                }

                                else {
                                    if (x[1] <= -0.00021585445938399062) {
                                        votes[1] += 1;
                                    }

                                    else {
                                        votes[1] += 1;
                                    }
                                }
                            }

                            else {
                                if (x[2] <= 11.375587463378906) {
                                    votes[1] += 1;
                                }

                                else {
                                    votes[1] += 1;
                                }
                            }
                        }

                        else {
                            votes[2] += 1;
                        }

                        // tree #9
                        if (x[0] <= 0.20694870501756668) {
                            if (x[2] <= 17.67820978164673) {
                                votes[1] += 1;
                            }

                            else {
                                if (x[3] <= -0.006144812563434243) {
                                    votes[0] += 1;
                                }

                                else {
                                    votes[0] += 1;
                                }
                            }
                        }

                        else {
                            votes[2] += 1;
                        }

                        // tree #10
                        if (x[1] <= 0.001433421391993761) {
                            if (x[1] <= 1.2377678558550542e-05) {
                                if (x[2] <= 16.6413516998291) {
                                    if (x[2] <= 8.296114921569824) {
                                        votes[2] += 1;
                                    }

                                    else {
                                        votes[1] += 1;
                                    }
                                }

                                else {
                                    if (x[2] <= 19.648120880126953) {
                                        votes[0] += 1;
                                    }

                                    else {
                                        votes[0] += 1;
                                    }
                                }
                            }

                            else {
                                votes[1] += 1;
                            }
                        }

                        else {
                            votes[2] += 1;
                        }

                        // return argmax of votes
                        uint8_t classIdx = 0;
                        float maxVotes = votes[0];

                        for (uint8_t i = 1; i < 3; i++) {
                            if (votes[i] > maxVotes) {
                                classIdx = i;
                                maxVotes = votes[i];
                            }
                        }

                        return classIdx;
                    }

                    /**
                    * Predict readable class name
                    */
                    const char* predictLabel(float *x) {
                        return idxToLabel(predict(x));
                    }

                    /**
                    * Convert class idx to readable name
                    */
                    const char* idxToLabel(uint8_t classIdx) {
                        switch (classIdx) {
                            case 0:
                            return "empty";
                            case 1:
                            return "fresh";
                            case 2:
                            return "stale";
                            default:
                            return "Houston we have a problem";
                        }
                    }

                protected:
                };
            }
        }
    }